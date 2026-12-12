from rest_framework import status
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate, get_user_model
from django.utils import timezone
from django.conf import settings
from django.shortcuts import redirect
from django.core.mail import EmailMultiAlternatives, EmailMessage, send_mail
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.db import IntegrityError
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from .tokens import account_activation_token
import logging
from rest_framework_simplejwt.views import TokenRefreshView
import re
from django.db import transaction
from rest_framework.throttling import UserRateThrottle
from django.utils.decorators import method_decorator
from threading import Thread
from django.views.decorators.csrf import csrf_exempt
from urllib.parse import urljoin, urlencode
from urllib import request as urllib_request, error as urllib_error
import json
import secrets
from datetime import timedelta
from decimal import Decimal

try:
    from web3 import Web3
    from eth_account.messages import encode_defunct
except ImportError:
    Web3 = None
    def encode_defunct(*args, **kwargs):
        raise ImportError('web3 is required for wallet signature verification')

try:
    from tronpy.proto import tron_pb2
    from tronpy.proto import transaction as tron_transaction_proto
    from tronpy.keys import Signature, hash_message as tron_hash_message
except Exception:
    tron_pb2 = None
    tron_transaction_proto = None
    Signature = None
    tron_hash_message = None

from .tokens import password_reset_token
from .models import (
    MINIMUM_EARNED_FOR_WITHDRAWAL,
    User,
    PlanPaymentInvoice,
    Transaction,
    UserPlan,
)
from plan.models import PlanDefinition
from .plan_payments import (
    InvalidPaymentTransaction,
    PaymentConfigurationError,
    check_plan_payment,
    get_tron_payment_client,
    normalize_wallet_address,
    submit_plan_payment_transaction,
)
from .serializers import (
    UserSerializer,
    RegisterSerializer,
    ActivatePlanSerializer,
    PlanPaymentReceiptSerializer,
    WithdrawSerializer,
)

logger = logging.getLogger(__name__)
User = get_user_model()


def _send_html_mail(subject, message, recipient_list, text_content=None, from_email=None):
    try:
        email_message = EmailMultiAlternatives(
            subject,
            text_content or 'Activa tu cuenta en RiseMe.',
            from_email or settings.DEFAULT_FROM_EMAIL,
            recipient_list,
        )
        email_message.attach_alternative(message, 'text/html')
        email_message.extra_headers['List-Unsubscribe'] = '<mailto:donotreply@boostme.app>'
        email_message.extra_headers['Auto-Submitted'] = 'auto-generated'
        email_message.extra_headers['Precedence'] = 'bulk'
        email_message.extra_headers['X-Auto-Response-Suppress'] = 'OOF, DR, RN, NRN'
        sent_count = email_message.send()
        logger.info("Email send attempt completed. Sent=%s recipients=%s", sent_count, recipient_list)
        return True, None
    except Exception as exc:
        logger.exception("Error sending email")
        return False, f"{type(exc).__name__}: {exc}"


def _sanitize_for_json(obj):
    """Recursively convert non-serializables to strings to avoid JSON encoder errors
    when constructing Response objects in edge cases (e.g., EmailMessage instances).
    """
    # Primitives are fine
    if obj is None or isinstance(obj, (str, bool, int, float)):
        return obj
    # Dict -> sanitize entries
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_json(v) for k, v in obj.items()}
    # List/tuple -> sanitize elements
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(v) for v in obj]
    # Fallback: convert to string
    try:
        return str(obj)
    except Exception:
        return repr(obj)


def _generate_wallet_nonce(length: int = 32) -> str:
    return secrets.token_hex(length)


def _wallet_nonce_expired(user: User) -> bool:
    if not user.wallet_nonce_created_at:
        return True
    expiration = user.wallet_nonce_created_at + timedelta(minutes=15)
    return timezone.now() > expiration


def _verify_wallet_signature(wallet_address: str, nonce: str, signature: str) -> bool:
    if Web3 is None:
        raise ImportError('web3 is required for wallet signature verification')
    try:
        message = encode_defunct(text=f"RiseMe verification nonce: {nonce}")
        signer = Web3().eth.account.recover_message(message, signature=signature)
        return signer.lower() == wallet_address.lower()
    except Exception as exc:
        logger.exception('Error verifying wallet signature: %s', exc)
        return False


def _verify_tron_message_signature(wallet_address: str, nonce: str, signature: str) -> bool:
    """Verify a TRON message signature for the RiseMe nonce message."""
    if Signature is None or tron_hash_message is None:
        raise ImportError('tronpy is required for TRON signature verification')
    try:
        msg = f"RiseMe verification nonce: {nonce}"
        # Normalize signature string
        sig_hex = signature
        if isinstance(sig_hex, str) and sig_hex.startswith('0x'):
            sig_hex = sig_hex[2:]

        # Try recovery with tronpy's hash helper first
        try:
            msg_hash = tron_hash_message(msg)
            sig = Signature.fromhex(sig_hex) if isinstance(sig_hex, str) else Signature(sig_hex)
            pub = sig.recover_public_key_from_msg_hash(msg_hash)
            signer_addr = pub.to_base58check_address()
            if signer_addr == wallet_address:
                return True
        except Exception:
            # fall through to alternative attempt
            logger.debug('Primary tron message recovery failed; trying alternative hash', exc_info=True)

        # Alternative: some providers use plain sha256 of the message bytes
        try:
            import hashlib
            msg_bytes = msg.encode('utf-8')
            sha_hash = hashlib.sha256(msg_bytes).digest()
            sig2 = Signature.fromhex(sig_hex) if isinstance(sig_hex, str) else Signature(sig_hex)
            pub2 = sig2.recover_public_key_from_msg_hash(sha_hash)
            signer_addr2 = pub2.to_base58check_address()
            if signer_addr2 == wallet_address:
                return True
        except Exception:
            logger.debug('Alternative sha256 recovery failed', exc_info=True)

        logger.warning('TRON message signature did not match expected address. provided=%s expected=%s', signature, wallet_address)
        return False
    except Exception as exc:
        logger.exception('Error verifying TRON message signature: %s', exc)
        return False


def _verify_tron_signed_transaction(wallet_address: str, nonce: str, signed_tx_input) -> bool:
    """Verify a signed TRON transaction (raw bytes or JSON) contains the nonce and was signed by wallet_address.
    Accepts either a hex/base64 string of the protobuf-serialized Transaction, or a JSON object with
    'raw_data' and 'signature' fields as returned by some TRON providers.
    """
    if tron_pb2 is None or tron_transaction_proto is None or Signature is None:
        raise ImportError('tronpy is required for TRON transaction verification')
    try:
        # Normalize input to a protobuf Transaction object
        tx = None
        # If it's a string, try hex or base64 decode to protobuf
        if isinstance(signed_tx_input, str):
            s = signed_tx_input.strip()
            # Try hex
            try:
                if s.startswith('0x'):
                    raw = bytes.fromhex(s[2:])
                else:
                    raw = bytes.fromhex(s)
                tx = tron_pb2.Transaction()
                tx.ParseFromString(raw)
            except Exception:
                # Try JSON
                try:
                    import json
                    obj = json.loads(s)
                    signed_tx_input = obj
                except Exception:
                    raise

        if isinstance(signed_tx_input, dict):
            # Convert raw_data dict to protobuf raw object
            raw_data = signed_tx_input.get('raw_data') or signed_tx_input.get('rawData')
            if raw_data is None:
                # Maybe the client already provided a serialized `raw_data` hex
                if 'raw_data_hex' in signed_tx_input:
                    raw_bytes = bytes.fromhex(signed_tx_input['raw_data_hex'])
                    tx = tron_pb2.Transaction()
                    tx.raw_data.ParseFromString(raw_bytes)
                else:
                    raise ValueError('raw_data not found in signed_tx object')
            else:
                raw_proto = tron_transaction_proto._raw_data_to_protobuf(raw_data)
                tx = tron_pb2.Transaction(raw_data=raw_proto)

            # Obtain signature value (first one)
            sig_list = signed_tx_input.get('signature') or signed_tx_input.get('signatures') or []
            if not sig_list and tx.signature:
                # protobuf parsed signatures as bytes
                sig_bytes = tx.signature[0]
            elif sig_list:
                first = sig_list[0]
                if isinstance(first, str):
                    sig_bytes = bytes.fromhex(first[2:] if first.startswith('0x') else first)
                else:
                    sig_bytes = first
        # If tx still None, maybe we parsed protobuf earlier
        if tx is None:
            raise ValueError('Could not parse signed_tx')

        # raw bytes to compute hash
        raw_bytes = tx.raw_data.SerializeToString()
        import hashlib
        message_hash = hashlib.sha256(raw_bytes).digest()

        # signature bytes
        if not hasattr(locals().get('sig_bytes', None), '__len__') or not locals().get('sig_bytes'):
            if tx.signature:
                sig_bytes = tx.signature[0]
            else:
                raise ValueError('No signature found in signed transaction')

        sig = Signature(sig_bytes)
        pub = sig.recover_public_key_from_msg_hash(message_hash)
        signer_addr = pub.to_base58check_address()
        if signer_addr != wallet_address:
            logger.warning('TRON signed_tx signer mismatch: expected %s got %s', wallet_address, signer_addr)
            return False

        # Verify nonce is embedded in any contract data field
        found_nonce = False
        nonce_bytes = bytes.fromhex(nonce)
        for c in tx.raw_data.contract:
            try:
                # parameter is Any; need to parse according to type_url
                # Tron trigger smart contract data accessible via parsed TriggerSmartContract
                # The generated classes already expose `.parameter` as Any with value bytes
                # Use the known Transaction.Contract types to access data when possible
                if c.parameter.type_url and b'TriggerSmartContract' in c.parameter.type_url.encode():
                    # parse TriggerSmartContract
                    t = tron_pb2.TriggerSmartContract()
                    t.ParseFromString(c.parameter.value)
                    data_bytes = t.data
                    if nonce_bytes in data_bytes:
                        found_nonce = True
                        break
            except Exception:
                continue

        if not found_nonce:
            logger.warning('Nonce not found inside signed TRON transaction')
            return False

        return True
    except Exception as exc:
        logger.exception('Error verifying TRON signed transaction: %s', exc)
        return False

SUPPORTED_WALLET_NETWORKS = ('polygon', 'bsc', 'tron')


def _normalize_wallet_address(wallet_address: str, wallet_network: str) -> str:
    wallet_address = (wallet_address or '').strip()
    wallet_network = (wallet_network or '').strip().lower()

    if wallet_network in ('polygon', 'bsc'):
        if not re.match(r'^0x[a-fA-F0-9]{40}$', wallet_address):
            raise ValueError('La dirección debe comenzar con 0x y tener 42 caracteres hexadecimales.')
        return wallet_address.lower()

    if wallet_network == 'tron':
        if not re.match(r'^T[1-9A-HJ-NP-Za-km-z]{33}$', wallet_address):
            raise ValueError('Dirección TRON inválida.')
        return wallet_address

    raise ValueError('Red de wallet no soportada.')


def _attach_jwt_cookies(resp, access_token, refresh_token, access_max_age, refresh_max_age):
    secure_access = settings.SIMPLE_JWT.get('AUTH_COOKIE_SECURE', False)
    secure_refresh = settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SECURE', False)

    resp.set_cookie(
        'access', access_token,
        httponly=True,
        secure=secure_access,
        samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_SAMESITE', 'Lax'),
        max_age=access_max_age,
        path='/'
    )
    resp.set_cookie(
        'refresh', refresh_token,
        httponly=True,
        secure=secure_refresh,
        samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SAMESITE', 'Lax'),
        max_age=refresh_max_age,
        path='/'
    )
    return resp


def _resolve_frontend_base_url(request):
    configured = (getattr(settings, 'FRONTEND_URL', '') or '').strip()
    if configured:
        return configured.rstrip('/')

    origin = (request.headers.get('Origin') or '').strip()
    if origin:
        return origin.rstrip('/')

    forwarded_proto = request.headers.get('X-Forwarded-Proto', request.scheme)
    forwarded_host = request.headers.get('X-Forwarded-Host', request.get_host())
    if forwarded_host:
        return f"{forwarded_proto}://{forwarded_host}".rstrip('/')

    return 'http://localhost:5173'

@method_decorator(csrf_exempt, name='dispatch')
class ContactView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            name = (request.data.get('name') or '').strip()
            email = (request.data.get('email') or '').strip()
            message = (request.data.get('message') or '').strip()

            if not all([name, email, message]):
                return Response({"error": "Todos los campos son requeridos"}, status=status.HTTP_400_BAD_REQUEST)

            subject = f"Solicitud de contacto desde RiseMe - {name}"
            body = (
                f"Nombre: {name}\n"
                f"Correo: {email}\n\n"
                f"Mensaje:\n{message}"
            )

            if not settings.EMAIL_HOST_USER or not settings.DEFAULT_FROM_EMAIL:
                logger.error(
                    "Contacto rechazado porque falta configuración de correo. "
                    "EMAIL_HOST_USER=%r DEFAULT_FROM_EMAIL=%r",
                    settings.EMAIL_HOST_USER,
                    settings.DEFAULT_FROM_EMAIL,
                )
                return Response(
                    {"error": "El servicio de correo no está configurado. Intenta más tarde."},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )

            sent, error = _send_html_mail(
                subject,
                f"<p><strong>Nombre:</strong> {name}<br/><strong>Correo:</strong> {email}</p><p>{message}</p>",
                [settings.EMAIL_HOST_USER],
                text_content=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
            )

            if not sent:
                logger.error("No se pudo enviar el mensaje de contacto: %s", error)
                return Response({"error": "No se pudo enviar el mensaje"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

            return Response({"message": "Tu mensaje fue enviado correctamente"}, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Error en contacto")
            return Response({"error": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [UserRateThrottle]
    
    def post(self, request):
        try:
            logger.info(f"Intento de registro desde IP: {request.META.get('REMOTE_ADDR')}")
            
            # Validar que el content type sea application/json
            if request.content_type != 'application/json':
                return Response({
                    "error": "Content-Type debe ser application/json",
                    "code": "invalid_content_type"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            serializer = RegisterSerializer(data=request.data)
            if not serializer.is_valid():
                errors = serializer.errors
                first_field = next(iter(errors))
                error = str(errors[first_field][0])
                error_codes = {
                    'email': 'email_exists' if 'Ya existe' in error else 'invalid_email',
                    'password': 'password_too_short' if 'al menos 8 caracteres' in error else 'invalid_registration',
                    'password2': 'password_mismatch',
                    'accepted_terms': 'terms_not_accepted',
                }
                return Response({
                    "error": error,
                    "code": error_codes.get(first_field, "invalid_registration"),
                    "details": errors,
                }, status=status.HTTP_400_BAD_REQUEST)

            # Crear usuario
            user = None
            with transaction.atomic():
                try:
                    user = serializer.save()

                    # Generar tokens JWT
                    refresh = RefreshToken.for_user(user)
                    access_token = str(refresh.access_token)
                    refresh_token = str(refresh)

                    # Serializar el usuario completo
                    try:
                        user_data = UserSerializer(user, context={'request': request}).data
                    except Exception as serializer_error:
                        logger.warning("No se pudo serializar el usuario tras el registro: %s", serializer_error)
                        user_data = {
                            "id": user.id,
                            "username": user.username,
                            "email": user.email,
                            "is_email_verified": user.is_email_verified,
                            "has_financial_activation": user.has_financial_activation,
                            "is_active": user.is_active,
                        }
                    
                    # Devolver respuesta completa con usuario serializado
                    response_data = {
                        "user": user_data,
                        "access": str(access_token),
                        "refresh": str(refresh),
                    }

                    response_data["message"] = "Registro exitoso. Tu cuenta está lista para iniciar sesión."

                    # Crear respuesta y configurar cookies
                    resp = Response(response_data, status=status.HTTP_201_CREATED)
                    
                    # Configurar cookies de JWT
                    access_max_age = int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds())
                    refresh_max_age = int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())
                    
                    # Configurar cookies según el entorno
                    secure_setting = settings.SIMPLE_JWT.get('AUTH_COOKIE_SECURE', not settings.DEBUG)
                    samesite_setting = settings.SIMPLE_JWT.get('AUTH_COOKIE_SAMESITE', 'Lax')
                    refresh_samesite_setting = settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SAMESITE', 'Lax')
                    refresh_secure_setting = settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SECURE', not settings.DEBUG)
                    
                    # Configurar cookie de acceso
                    resp.set_cookie(
                        'access', 
                        access_token, 
                        httponly=True, 
                        secure=secure_setting,
                        samesite=samesite_setting,
                        max_age=access_max_age,
                        path='/'
                    )
                    
                    # Configurar cookie de refresh
                    resp.set_cookie(
                        'refresh', 
                        refresh_token, 
                        httponly=True, 
                        secure=refresh_secure_setting,
                        samesite=refresh_samesite_setting,
                        max_age=refresh_max_age,
                        path='/'
                    )
                    
                    return resp
                    
                except Exception as user_error:
                    logger.error(f"Error al crear el usuario: {user_error}", exc_info=True)
                    raise Exception(f"Error al crear la cuenta: {str(user_error)}")
                    
        except Exception as e:
            logger.error(f"Error en el registro: {str(e)}", exc_info=True)
            return Response({
                "error": "No se pudo completar el registro. Intenta de nuevo.",
                "code": "registration_failed",
                "detail": str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@method_decorator(csrf_exempt, name='dispatch')
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            username = (request.data.get('username') or request.data.get('email') or '').strip()
            password = request.data.get('password') or ''

            if not username or not password:
                return Response({
                    'error': 'Usuario y contraseña son requeridos',
                    'code': 'missing_credentials'
                }, status=status.HTTP_400_BAD_REQUEST)

            user = None
            if '@' in username:
                try:
                    account = User.objects.get(email__iexact=username)
                except User.DoesNotExist:
                    account = None
                if account:
                    user = authenticate(username=account.username, password=password)
            else:
                user = authenticate(username=username, password=password)
            if not user:
                return Response({
                    'error': 'Credenciales inválidas',
                    'code': 'invalid_credentials'
                }, status=status.HTTP_401_UNAUTHORIZED)

            if not user.is_verified:
                return Response({
                    'error': 'Debes verificar tu cuenta antes de iniciar sesión',
                    'code': 'account_not_verified'
                }, status=status.HTTP_403_FORBIDDEN)

            refresh = RefreshToken.for_user(user)
            access_token = str(refresh.access_token)
            refresh_token = str(refresh)

            user_data = UserSerializer(user, context={'request': request}).data
            response_payload = {
                'access': access_token,
                'refresh': refresh_token,
                'token_type': 'Bearer',
                'expires_in': int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
                'user': user_data,
            }

            resp = Response(response_payload, status=status.HTTP_200_OK)
            access_max_age = int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds())
            refresh_max_age = int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())

            resp.set_cookie(
                'access', access_token,
                httponly=True,
                secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_SECURE', not settings.DEBUG),
                samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_SAMESITE', 'Lax'),
                max_age=access_max_age,
                path='/'
            )
            resp.set_cookie(
                'refresh', refresh_token,
                httponly=True,
                secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SECURE', not settings.DEBUG),
                samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SAMESITE', 'Lax'),
                max_age=refresh_max_age,
                path='/'
            )

            return resp
        except Exception as exc:
            logger.error('Error en LoginView: %s', exc, exc_info=True)
            return Response({
                'error': 'Error al iniciar sesión',
                'code': 'login_error',
                'detail': str(exc) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class GoogleAuthView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if not settings.GOOGLE_OAUTH_CLIENT_ID:
            return Response(
                {
                    'error': 'El inicio de sesión con Google no está configurado.',
                    'code': 'google_auth_not_configured',
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        credential = request.data.get('credential')
        intent = request.data.get('intent', 'login')
        if not isinstance(credential, str) or not credential:
            return Response(
                {'error': 'No se recibió la credencial de Google.', 'code': 'missing_credential'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if intent not in ('login', 'register'):
            return Response(
                {'error': 'La operación de Google no es válida.', 'code': 'invalid_intent'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            claims = id_token.verify_oauth2_token(
                credential,
                GoogleRequest(),
                settings.GOOGLE_OAUTH_CLIENT_ID,
            )
        except ValueError:
            return Response(
                {'error': 'La credencial de Google no es válida o expiró.', 'code': 'invalid_google_credential'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        except GoogleAuthError as error:
            logger.warning('Google identity verification unavailable (%s).', type(error).__name__)
            return Response(
                {'error': 'No se pudo verificar la cuenta de Google. Inténtalo más tarde.', 'code': 'google_verification_unavailable'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        email = claims.get('email')
        if (
            not claims.get('sub')
            or not isinstance(email, str)
            or not email.strip()
            or claims.get('email_verified') is not True
        ):
            return Response(
                {'error': 'Google no confirmó una dirección de correo verificada.', 'code': 'unverified_google_email'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        email = email.strip().lower()
        user = User.objects.filter(email__iexact=email).first()
        created = False

        if not user:
            if intent != 'register':
                return Response(
                    {
                        'error': 'No existe una cuenta con ese correo. Regístrate primero.',
                        'code': 'google_account_not_found',
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )
            if request.data.get('accepted_terms') is not True:
                return Response(
                    {
                        'error': 'Debes aceptar los términos y condiciones para crear una cuenta.',
                        'code': 'terms_not_accepted',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            full_name = (claims.get('name') or '').strip().split()
            registration_data = {
                'first_name': (claims.get('given_name') or (full_name[0] if full_name else 'Google'))[:150],
                'last_name': (claims.get('family_name') or 'Usuario')[:150],
                'email': email,
                'password': f'{secrets.token_urlsafe(32)}aA1!',
                'password2': '',
                'accepted_terms': True,
                'referral_code': request.data.get('referral_code') or '',
            }
            registration_data['password2'] = registration_data['password']

            try:
                with transaction.atomic():
                    serializer = RegisterSerializer(data=registration_data)
                    serializer.is_valid(raise_exception=True)
                    user = serializer.save()
                    user.set_unusable_password()
                    user.save(update_fields=['password'])
                    created = True
            except IntegrityError:
                user = User.objects.filter(email__iexact=email).first()
                if user is None:
                    raise

        if not user.is_active:
            return Response(
                {'error': 'Esta cuenta está desactivada.', 'code': 'account_disabled'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not user.is_email_verified:
            user.is_email_verified = True
            user.save(update_fields=['is_email_verified'])

        refresh = RefreshToken.for_user(user)
        access_token = str(refresh.access_token)
        refresh_token = str(refresh)
        response = Response(
            {
                'access': access_token,
                'token_type': 'Bearer',
                'expires_in': int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
                'user': UserSerializer(user, context={'request': request}).data,
                'created': created,
            },
            status=status.HTTP_200_OK,
        )
        return _attach_jwt_cookies(
            response,
            access_token,
            refresh_token,
            int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
            int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()),
        )


@method_decorator(csrf_exempt, name='dispatch')
class VerifyWalletSignatureView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        wallet_address_raw = (request.data.get('wallet_address') or '').strip()
        wallet_network = (request.data.get('wallet_network') or 'polygon').strip().lower()
        nonce = (request.data.get('nonce') or '').strip()
        signature = request.data.get('signature')
        signed_tx = request.data.get('signed_tx')

        # Basic required fields
        if not wallet_address_raw or not nonce:
            return Response({
                'error': 'wallet_address y nonce son requeridos',
                'code': 'missing_fields'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Normalize/validate address according to network
        try:
            wallet_address = _normalize_wallet_address(wallet_address_raw, wallet_network)
        except ValueError as exc:
            return Response({
                'error': str(exc),
                'code': 'invalid_wallet_address'
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(wallet_address=wallet_address)
        except User.DoesNotExist:
            return Response({
                'error': 'Usuario con esa wallet no encontrado',
                'code': 'user_not_found'
            }, status=status.HTTP_404_NOT_FOUND)

        if user.is_wallet_verified:
            return Response({
                'message': 'Wallet ya está verificada',
                'user': UserSerializer(user, context={'request': request}).data
            }, status=status.HTTP_200_OK)

        if user.wallet_nonce != nonce:
            return Response({
                'error': 'Nonce inválido',
                'code': 'invalid_nonce'
            }, status=status.HTTP_400_BAD_REQUEST)

        if _wallet_nonce_expired(user):
            return Response({
                'error': 'Nonce expirado',
                'code': 'nonce_expired'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Network-specific verification
        if wallet_network in ('polygon', 'bsc'):
            if not signature:
                return Response({
                    'error': 'signature es requerido para redes EVM',
                    'code': 'missing_signature'
                }, status=status.HTTP_400_BAD_REQUEST)
            if not _verify_wallet_signature(wallet_address, nonce, signature):
                return Response({
                    'error': 'Firma inválida',
                    'code': 'invalid_signature'
                }, status=status.HTTP_400_BAD_REQUEST)

        elif wallet_network == 'tron':
            if not re.match(r'^T[1-9A-HJ-NP-Za-km-z]{33}$', wallet_address):
                return Response({
                    'error': 'Dirección TRON inválida',
                    'code': 'invalid_wallet_address'
                }, status=status.HTTP_400_BAD_REQUEST)

            # Prefer message signature if present; otherwise allow signed_tx
            if signature:
                if not _verify_tron_message_signature(wallet_address, nonce, signature):
                    return Response({
                        'error': 'Firma inválida',
                        'code': 'invalid_signature'
                    }, status=status.HTTP_400_BAD_REQUEST)
            elif signed_tx:
                if not _verify_tron_signed_transaction(wallet_address, nonce, signed_tx):
                    return Response({
                        'error': 'Firma de transacción inválida o nonce no presente',
                        'code': 'invalid_signed_tx'
                    }, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({
                    'error': 'signature o signed_tx son requeridos para TRON',
                    'code': 'missing_tron_signature'
                }, status=status.HTTP_400_BAD_REQUEST)

        else:
            return Response({
                'error': 'Red de wallet no soportada',
                'code': 'invalid_wallet_network'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Mark user as verified and active
        user.is_wallet_verified = True
        user.is_active = True
        user.wallet_nonce = ''
        user.wallet_network = wallet_network
        user.save(update_fields=['is_wallet_verified', 'is_active', 'wallet_nonce', 'wallet_network'])

        return Response({
            'message': 'Wallet verificada exitosamente',
            'user': UserSerializer(user, context={'request': request}).data
        }, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            refresh_token = request.data.get("refresh_token")
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
            response = Response({"message": "Sesión cerrada exitosamente"}, status=status.HTTP_200_OK)
            response.delete_cookie('access', path='/')
            response.delete_cookie('refresh', path='/')
            return response
        except Exception as e:
            return Response({"error": "Error al cerrar sesión"}, status=status.HTTP_400_BAD_REQUEST)

@method_decorator(csrf_exempt, name='dispatch')
class CustomTokenRefreshView(TokenRefreshView):
    """
    Vista personalizada para renovar tokens de acceso
    """
    def post(self, request, *args, **kwargs):
        try:
            # Obtener el refresh token del request o de la cookie
            refresh_token = request.data.get('refresh') or request.COOKIES.get('refresh')
            
            if not refresh_token:
                return Response({
                    'error': 'Refresh token es requerido',
                    'code': 'missing_refresh_token'
                }, status=status.HTTP_400_BAD_REQUEST)

            # Intentar crear un nuevo token
            refresh = RefreshToken(refresh_token)
            
            # Verificar si el refresh token está en la blacklist
            if hasattr(refresh, 'check_blacklist'):
                if refresh.check_blacklist():
                    return Response({
                        'error': 'Refresh token inválido o expirado',
                        'code': 'token_blacklisted'
                    }, status=status.HTTP_401_UNAUTHORIZED)

            # Obtener el usuario del token
            user = refresh.user
            
            # Verificar el estado del usuario
            if not user.is_verified:
                return Response({
                    'error': 'Cuenta no verificada',
                    'code': 'account_not_verified'
                }, status=status.HTTP_401_UNAUTHORIZED)

            # Generar nuevo access token
            access_token = str(refresh.access_token)
            
            # Si ROTATE_REFRESH_TOKENS=True, generar nuevo refresh token
            refresh_token_new = str(refresh)
            
            # Serializar el usuario
            user_data = UserSerializer(user, context={'request': request}).data
            
            response_data = {
                'access': access_token,
                'refresh': refresh_token_new,
                'token_type': 'Bearer',
                'expires_in': int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
                'user': user_data
            }

            resp = Response(response_data, status=status.HTTP_200_OK)

            # Actualizar cookies
            access_max_age = int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds())
            refresh_max_age = int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())

            resp.set_cookie(
                'access', access_token,
                httponly=True,
                secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_SECURE', not settings.DEBUG),
                samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_SAMESITE', 'Lax'),
                max_age=access_max_age,
                path='/'
            )
            resp.set_cookie(
                'refresh', refresh_token_new,
                httponly=True,
                secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SECURE', not settings.DEBUG),
                samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SAMESITE', 'Lax'),
                max_age=refresh_max_age,
                path='/'
            )

            return resp

        except Exception as e:
            return Response({
                'error': 'Error al renovar el token',
                'code': 'token_refresh_error',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_401_UNAUTHORIZED)

@method_decorator(csrf_exempt, name='dispatch')
class ResetPasswordView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, uidb64, token):
        try:
            uidb64 = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uidb64)

            if password_reset_token.check_token(user, token):
                return Response({
                    "message": "Token válido",
                    "uid": uidb64,
                    "token": token
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    "error": "Token inválido o expirado"
                }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return Response({
                "error": "Error al verificar token"
            }, status=status.HTTP_400_BAD_REQUEST)

    def post(self, request, uidb64, token):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uid)

            if password_reset_token.check_token(user, token):
                password = request.data.get('password')
                password2 = request.data.get('password2')

                if password != password2:
                    return Response({
                        "error": "Las contraseñas no coinciden"
                    }, status=status.HTTP_400_BAD_REQUEST)

                user.set_password(password)
                user.save()

                return Response({
                    "message": "Contraseña actualizada exitosamente"
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    "error": "Token inválido o expirado"
                }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return Response({
                "error": "Error al actualizar contraseña"
            }, status=status.HTTP_400_BAD_REQUEST)

@method_decorator(csrf_exempt, name='dispatch')
class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            email = request.data.get('email', '').strip().lower()
            if not email:
                return Response({
                    'error': 'Email es requerido',
                    'code': 'missing_email'
                }, status=status.HTTP_400_BAD_REQUEST)

            try:
                user = User.objects.get(email=email)

                # Generar token de recuperación
                token = password_reset_token.make_token(user)
                uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
                
                # Construir URL de reset
                reset_url = f"{settings.FRONTEND_URL}/reset-password/{uidb64}/{token}/"
                
                # Preparar email
                mail_subject = 'Recupera tu contraseña'
                message = render_to_string('users/reset_password_email.html', {
                    'user': user,
                    'reset_url': reset_url,
                })
                
                def _send_reset():
                    try:
                        send_mail(
                            mail_subject,
                            '',
                            settings.DEFAULT_FROM_EMAIL,
                            [email],
                            fail_silently=False,
                            html_message=message,
                        )
                    except Exception:
                        logger.exception("Error sending password reset email")

                Thread(target=_send_reset).start()

                logger.info(f"Email de recuperación enviado a {email}")

                return Response({
                    'message': 'Si el email existe en nuestro sistema, recibirás instrucciones para recuperar tu contraseña'
                }, status=status.HTTP_200_OK)

            except User.DoesNotExist:
                # Evitar filtrar si existe o no
                return Response({
                    'message': 'Si el email existe en nuestro sistema, recibirás instrucciones para recuperar tu contraseña'
                }, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Error en ForgotPasswordView: {str(e)}", exc_info=True)
            return Response({
                'error': 'Error interno del servidor',
                'code': 'server_error',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class DepositView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            # Verificar que la cuenta esté verificada
            if not request.user.is_verified:
                return Response({
                    "error": "Debes verificar tu cuenta antes de realizar un depósito",
                    "code": "account_not_verified"
                }, status=status.HTTP_403_FORBIDDEN)

            amount_usdt = float(request.data.get('amount', 0))
            if amount_usdt <= 0:
                return Response({
                    "error": "Monto inválido",
                    "code": "invalid_amount"
                }, status=status.HTTP_400_BAD_REQUEST)

            user = request.user
            boost_equiv = Decimal(str(amount_usdt)) * Transaction.CONVERSION_RATE

            with transaction.atomic():
                # Actualizar cuenta y balance
                user.is_active = True
                user.has_financial_activation = True
                user.boost_balance += boost_equiv
                user.purchased_boost += boost_equiv
                user.save()

                # Registrar la transacción
                Transaction.objects.create(
                    user=user,
                    transaction_type='deposit',
                    usdt_amount=amount_usdt,
                    boost_amount=boost_equiv,
                    status='completed'
                )

                # Serializar el usuario actualizado
                user_data = UserSerializer(user, context={'request': request}).data

            return Response({
                "message": "Depósito confirmado. Tu cuenta ya está activa.",
                "user": user_data,
                "boost_added": boost_equiv
            }, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Error en el depósito: {str(e)}", exc_info=True)
            return Response({
                "error": "Error procesando el depósito",
                "code": "deposit_error",
                "detail": str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@method_decorator(csrf_exempt, name='dispatch')
class UserStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            user = request.user
            
            # Serializar el usuario
            user_data = UserSerializer(user, context={'request': request}).data
            
            return Response({
                "user": user_data,
                "status": {
                    "is_email_verified": user.is_email_verified,
                    "is_wallet_verified": user.is_wallet_verified,
                    "is_verified": user.is_verified,
                    "has_financial_activation": user.has_financial_activation,
                    "is_active": user.is_active,
                    "can_withdraw": user.can_withdraw,
                    "next_step": self.get_next_step(user)
                }
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            logger.error(f"Error en UserStatusView: {str(e)}", exc_info=True)
            return Response({
                "error": "Error al obtener el estado del usuario",
                "code": "status_error",
                "detail": str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def get_next_step(self, user):
        """Determina el siguiente paso que debe seguir el usuario"""
        if not user.is_verified:
            return "verify_account"
        if not user.has_financial_activation:
            return "make_deposit"
        return "complete"

@method_decorator(csrf_exempt, name='dispatch')
class ActivatePlanView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request):
        try:
            user = request.user
            # Aceptar tanto 'plan' (frontend) como 'plan_name' (posible clientes)
            plan_name = request.data.get('plan') or request.data.get('plan_name') or 'Free'
            if plan_name not in dict(UserPlan.PLAN_CHOICES):
                return Response(
                    {'error': 'El plan seleccionado no es válido.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if plan_name != 'Free' and not user.can_access_paid_plans:
                return Response(
                    {
                        'error': 'Los planes pagos están pausados hasta verificar el pago en el servidor.',
                        'code': 'payment_verification_required',
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )
            
            # Obtener o crear el UserPlan
            user_plan, created = UserPlan.objects.get_or_create(
                user=user,
                defaults={
                    'plan_name': plan_name,
                    'is_active': True
                }
            )
            
            if not created:
                # Si ya existe, actualizarlo
                user_plan.plan_name = plan_name
                user_plan.is_active = True
                user_plan.save()
            
            # Activate the plan; paid-plan tasks are generated when requested for the day.
            try:
                user_plan.activate_plan()
            except Exception as exc:
                logger.error("Excepción al ejecutar user_plan.activate_plan()", exc_info=True)
                # Re-raise so outer try/except logs and returns a 500 as well,
                # but we've logged the precise location already.
                raise

            user.refresh_from_db()

            # Marcar la activación financiera del usuario
            if not user.has_financial_activation:
                user.has_financial_activation = True
                user.is_active = True
                user.save()

            # Generar tokens y setear cookies para que el navegador los almacene de forma segura
            refresh = RefreshToken.for_user(user)
            access_token = str(refresh.access_token)
            refresh_token = str(refresh)

            # Serializar la respuesta
            user_data = UserSerializer(user, context={'request': request}).data

            resp_payload = {
                'message': f'Plan {plan_name} activado exitosamente',
                'user': user_data,
                'plan': {
                    'name': user_plan.plan_name,
                    'daily_tasks': user_plan.daily_tasks,
                    'bonus_percentage': user_plan.bonus_percentage,
                    'weekly_withdrawal_limit': user.weekly_withdrawal_cap
                }
            }

            # Sanitizar antes de crear la Response
            resp = Response(_sanitize_for_json(resp_payload), status=status.HTTP_200_OK)

            access_max_age = int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds())
            refresh_max_age = int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())

            resp.set_cookie(
                'access', access_token,
                httponly=True,
                secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_SECURE', not settings.DEBUG),
                samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_SAMESITE', 'Lax'),
                max_age=access_max_age,
                path='/'
            )
            resp.set_cookie(
                'refresh', refresh_token,
                httponly=True,
                secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SECURE', not settings.DEBUG),
                samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SAMESITE', 'Lax'),
                max_age=refresh_max_age,
                path='/'
            )

            return resp
            
        except Exception as e:
            logger.error(f"Error al activar plan: {str(e)}", exc_info=True)
            return Response({
                'error': 'Error al activar el plan',
                'code': 'activation_error',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def _serialize_plan_payment_invoice(invoice, request):
    payload = {
        'id': str(invoice.pk),
        'plan_name': invoice.plan_name,
        'usdt_amount': str(invoice.usdt_amount),
        'network': 'tron',
        'token_address': settings.TRON_USDT_CONTRACT_ADDRESS,
        'token_decimals': settings.TRON_USDT_DECIMALS,
        'recipient_address': invoice.recipient_address,
        'payer_address': invoice.payer_address,
        'status': invoice.status,
        'has_receipt': bool(invoice.payment_screenshot),
        'tx_hash': invoice.tx_hash or invoice.submitted_tx_hash,
        'confirmations_required': settings.PLAN_PAYMENT_CONFIRMATIONS,
        'message': (
            'Pago confirmado. Activando tu plan.'
            if invoice.status == 'confirmed'
            else 'Esperando el depósito y sus confirmaciones en TRON.'
        ),
    }
    if invoice.status == 'confirmed':
        user = User.objects.get(pk=invoice.user_id)
        payload['user'] = UserSerializer(user, context={'request': request}).data
    return payload


class PlanPaymentInvoiceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        plan_name = request.data.get('plan')
        payment_method = request.data.get('payment_method')
        if payment_method not in ('wallet', 'deposit', 'manual'):
            return Response(
                {'error': 'Selecciona un método de pago válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan = PlanDefinition.objects.filter(
            name=plan_name,
            is_active=True,
        ).first()
        if not plan or plan.is_free or plan.price <= 0:
            return Response(
                {'error': 'El plan de pago seleccionado no es válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payer_address = ''
        if payment_method == 'wallet':
            try:
                payer_address = normalize_wallet_address(
                    request.data.get('payer_address')
                )
            except ValueError as error:
                return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)
            except PaymentConfigurationError as error:
                return Response(
                    {'error': str(error), 'code': 'payment_verification_unavailable'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
        if (
            payment_method == 'wallet'
            and request.user.is_wallet_verified
            and request.user.wallet_network == 'tron'
            and (request.user.wallet_address or '') != payer_address
        ):
            return Response(
                {
                    'error': 'Conecta la misma wallet que tienes verificada en tu cuenta.',
                    'code': 'wallet_mismatch',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            tron_client, _token_address, recipient_address = get_tron_payment_client()
            start_block = tron_client.get_latest_block_number()
        except PaymentConfigurationError as error:
            return Response(
                {'error': str(error), 'code': 'payment_verification_unavailable'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as error:
            logger.warning('Could not create TRON payment invoice (%s).', type(error).__name__)
            return Response(
                {
                    'error': 'No se pudo preparar el pago en TRON. Inténtalo más tarde.',
                    'code': 'payment_invoice_unavailable',
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        invoice = PlanPaymentInvoice.objects.create(
            user=request.user,
            plan_name=plan.name,
            usdt_amount=plan.price,
            payer_address=payer_address,
            recipient_address=recipient_address,
            start_block=start_block,
            last_scanned_block=start_block,
        )
        return Response(
            _serialize_plan_payment_invoice(invoice, request),
            status=status.HTTP_201_CREATED,
        )


class PlanPaymentInvoiceStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get_invoice(self, request, invoice_id):
        return PlanPaymentInvoice.objects.filter(
            pk=invoice_id,
            user=request.user,
        ).first()

    def get(self, request, invoice_id):
        invoice = self.get_invoice(request, invoice_id)
        if not invoice:
            return Response(
                {'error': 'No se encontró el pago pendiente.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            invoice = check_plan_payment(invoice)
        except InvalidPaymentTransaction as error:
            return Response(
                {'error': str(error), 'code': 'invalid_payment_transaction'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PaymentConfigurationError as error:
            return Response(
                {'error': str(error), 'code': 'payment_verification_unavailable'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(_serialize_plan_payment_invoice(invoice, request))

    def post(self, request, invoice_id):
        invoice = self.get_invoice(request, invoice_id)
        if not invoice:
            return Response(
                {'error': 'No se encontró el pago pendiente.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            invoice = submit_plan_payment_transaction(
                invoice,
                request.data.get('tx_hash'),
            )
        except ValueError as error:
            return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)
        except InvalidPaymentTransaction as error:
            return Response(
                {'error': str(error), 'code': 'invalid_payment_transaction'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PaymentConfigurationError as error:
            return Response(
                {'error': str(error), 'code': 'payment_verification_unavailable'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(_serialize_plan_payment_invoice(invoice, request))


class PlanPaymentReceiptView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, invoice_id):
        invoice = PlanPaymentInvoice.objects.filter(
            pk=invoice_id,
            user=request.user,
        ).first()
        if not invoice:
            return Response(
                {'error': 'No se encontró el pago pendiente.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if invoice.payment_screenshot:
            return Response(
                {'error': 'Ya se adjuntó una captura para este pago.'},
                status=status.HTTP_409_CONFLICT,
            )

        serializer = PlanPaymentReceiptSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        invoice.payment_screenshot = serializer.validated_data['screenshot']
        invoice.save(update_fields=['payment_screenshot'])
        return Response(_serialize_plan_payment_invoice(invoice, request))


@method_decorator(csrf_exempt, name='dispatch')
class WithdrawView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            serializer = WithdrawSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            boost_amount = serializer.validated_data['boost_amount']
            wallet_address = serializer.validated_data['wallet_address']
            network = (serializer.validated_data.get('network') or 'polygon').lower()

            user = request.user
            if user.earned_boost <= MINIMUM_EARNED_FOR_WITHDRAWAL:
                return Response({
                    'error': 'Necesitas tener más de 600 Rise ganados para retirar.',
                    'code': 'minimum_earned_balance'
                }, status=status.HTTP_400_BAD_REQUEST)

            from referrals.models import ReferralSystem, get_referral_plan_settings
            last_withdrawal = Transaction.objects.filter(
                user=user,
                transaction_type='withdrawal',
                tx_status__in=['pending_blockchain', 'confirmed'],
            ).order_by('-created_at').first()
            referral_query = ReferralSystem.objects.filter(referred_by=user)
            if last_withdrawal:
                referral_query = referral_query.filter(created_at__gt=last_withdrawal.created_at)
            new_referrals = referral_query.count()
            required_referrals = get_referral_plan_settings(user.plan_name)['min_referrals']
            if new_referrals < required_referrals:
                return Response({
                    'error': f'Necesitas {required_referrals} referidos nuevos desde tu último retiro. Tienes {new_referrals}.',
                    'code': 'insufficient_new_referrals',
                    'required_referrals': required_referrals,
                    'available_referrals': new_referrals
                }, status=status.HTTP_400_BAD_REQUEST)

            if not user.can_withdraw:
                return Response({
                    'error': 'No tienes saldo disponible para retirar o alcanzaste el límite semanal',
                    'code': 'cannot_withdraw'
                }, status=status.HTTP_400_BAD_REQUEST)

            if boost_amount > user.earned_boost:
                return Response({
                    'error': 'Solo puedes retirar Rise ganado dentro de RiseMe.',
                    'code': 'insufficient_earned_boost'
                }, status=status.HTTP_400_BAD_REQUEST)

            if user.current_week_withdrawal_total + boost_amount > user.weekly_withdrawal_cap:
                return Response({
                    'error': 'Límite semanal de retiro superado',
                    'code': 'weekly_limit_exceeded'
                }, status=status.HTTP_400_BAD_REQUEST)

            if boost_amount > user.boost_balance:
                return Response({
                    'error': 'Saldo Rise insuficiente',
                    'code': 'insufficient_balance'
                }, status=status.HTTP_400_BAD_REQUEST)

            transaction = Transaction.objects.create(
                user=user,
                transaction_type='withdrawal',
                boost_amount=boost_amount,
                user_wallet_address=wallet_address,
                blockchain_network=network,
                status='pending',
                description='Solicitud de retiro Rise a USDT'
            )

            if not transaction.complete_withdrawal():
                return Response({
                    'error': transaction.description or 'No se pudo procesar el retiro',
                    'code': 'withdrawal_failed'
                }, status=status.HTTP_400_BAD_REQUEST)

            # Enviar notificación por email al usuario informando tiempos de espera
            def _send_withdraw_email():
                try:
                    subject = 'Confirmación de retiro en RiseMe'
                    # Texto plano como fallback
                    plain_message = (
                        f"Hola {user.username},\n\n"
                        f"Tu solicitud de retiro de {boost_amount} Rise ha sido procesada. "
                        f"El monto convertido corresponde a {transaction.usdt_amount} USDT y será acreditado en tu wallet. "
                        f"Hash de transacción: {transaction.tx_hash}\n"
                        "Por favor espera hasta 2-5 minutos para la confirmación de tu retiro en Polygon.\n\n"
                        "Gracias por usar RiseMe.\n"
                    )

                    html_message = render_to_string('users/withdrawal_email.html', {
                        'user': user,
                        'boost_amount': boost_amount,
                        'usdt_amount': transaction.usdt_amount,
                        'tx_hash': transaction.tx_hash,
                        'wait_minutes': 5,
                        'domain': settings.FRONTEND_URL,
                        'protocol': 'https' if not settings.DEBUG else 'http',
                        'now': timezone.now(),
                    })

                    send_mail(
                        subject,
                        plain_message,
                        settings.DEFAULT_FROM_EMAIL,
                        [user.email],
                        fail_silently=False,
                        html_message=html_message,
                    )
                except Exception:
                    logger.exception('Error enviando email de confirmación de retiro')

            Thread(target=_send_withdraw_email).start()

            return Response({
                'message': 'Retiro procesado correctamente',
                'withdrawn_boost': float(boost_amount),
                'received_usdt': float(transaction.usdt_amount),
                'tx_hash': transaction.tx_hash,
                'wallet_balance_usdt': float(user.balance),
                'current_week_withdrawn': float(user.current_week_withdrawal_total)
            }, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Error en WithdrawView: {str(e)}", exc_info=True)
            return Response({
                'error': 'Error procesando el retiro',
                'code': 'withdrawal_error',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@method_decorator(csrf_exempt, name='dispatch')
class EmailVerificationView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, uidb64, token):
        try:
            # Decodificar el uidb64
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uid)

            # Verificar el token
            if account_activation_token.check_token(user, token):
                # Activar el usuario
                user.is_active = True
                user.is_email_verified = True
                user.save()

                # Generar tokens JWT
                refresh = RefreshToken.for_user(user)
                access_token = refresh.access_token

                # Serializar el usuario
                user_data = UserSerializer(user, context={'request': request}).data

                response_data = {
                    "message": "Email verificado exitosamente",
                    "user": user_data,
                    "access": str(access_token),
                    "refresh": str(refresh)
                }

                # Configurar cookies
                resp = Response(response_data, status=status.HTTP_200_OK)
                access_max_age = int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds())
                refresh_max_age = int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())

                resp.set_cookie(
                    'access', access_token,
                    httponly=True,
                    secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_SECURE', not settings.DEBUG),
                    samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_SAMESITE', 'Lax'),
                    max_age=access_max_age,
                    path='/'
                )
                resp.set_cookie(
                    'refresh', refresh,
                    httponly=True,
                    secure=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SECURE', not settings.DEBUG),
                    samesite=settings.SIMPLE_JWT.get('AUTH_COOKIE_REFRESH_TOKEN_SAMESITE', 'Lax'),
                    max_age=refresh_max_age,
                    path='/'
                )

                return resp
            else:
                return Response({
                    "error": "Token de verificación inválido o expirado"
                }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.error(f"Error en EmailVerificationView: {str(e)}", exc_info=True)
            return Response({
                "error": "Error al verificar el email"
            }, status=status.HTTP_400_BAD_REQUEST)

@method_decorator(csrf_exempt, name='dispatch')
class ResendVerificationView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            email = request.data.get('email', '').strip().lower()
            if not email:
                return Response({
                    'error': 'Email es requerido',
                    'code': 'missing_email'
                }, status=status.HTTP_400_BAD_REQUEST)

            try:
                user = User.objects.get(email=email)

                # Solo permitir reenviar si el usuario no ha verificado su email
                if user.is_email_verified:
                    return Response({
                        'error': 'El email ya ha sido verificado',
                        'code': 'email_already_verified'
                    }, status=status.HTTP_400_BAD_REQUEST)

                # Generar token de verificación
                token = account_activation_token.make_token(user)
                uidb64 = urlsafe_base64_encode(force_bytes(user.pk))

                # Crear link de verificación
                frontend_url = settings.FRONTEND_URL.rstrip('/')
                verification_link = urljoin(
                    frontend_url,
                    f"/verify-email/{uidb64}/{token}/"
                )

                # Construir mensaje de email
                mail_subject = 'Activa tu cuenta en RiseMe'

                # Verificar si existe el template de email
                try:
                    message = render_to_string('users/acc_active_email.html', {
                        'user': user,
                        'verification_link': verification_link,
                        'uidb64': uidb64,
                        'token': token,
                        'domain': frontend_url,
                        'protocol': 'https' if not settings.DEBUG else 'http',
                    })
                except Exception as template_error:
                    logger.error(f"Error al renderizar el template de email: {template_error}")
                    # Crear un mensaje simple si el template falla
                    message = f"""
                    <h2>Bienvenido a RiseMe, {user.username}!</h2>
                    <p>Gracias por registrarte. Para activar tu cuenta, por favor haz clic en el siguiente enlace:</p>
                    <p><a href="{verification_link}">Verificar mi cuenta</a></p>
                    <p>Si no puedes hacer clic en el enlace, copia y pega la siguiente URL en tu navegador:</p>
                    <p>{verification_link}</p>
                    <p>Si no creaste esta cuenta, puedes ignorar este mensaje.</p>
                    """

                plain_text = (
                    f"Hola {user.username},\n\n"
                    f"Gracias por registrarte en RiseMe. Confirma tu correo aquí: {verification_link}\n\n"
                    "Si no creaste esta cuenta, puedes ignorar este mensaje."
                )

                # Intentar enviar el email
                email_sent, email_error = _send_html_mail(mail_subject, message, [email], text_content=plain_text)

                if email_sent:
                    logger.info(f"Email de verificación reenviado a {email}")
                    return Response({
                        'message': 'Email de verificación reenviado correctamente. Revisa tu correo.',
                        'email': email
                    }, status=status.HTTP_200_OK)
                else:
                    logger.error(f"No se pudo reenviar el email de verificación a {email}: {email_error}")
                    return Response({
                        'error': 'No se pudo enviar el email de verificación',
                        'code': 'email_not_sent',
                        'detail': email_error or 'No se pudo enviar el email'
                    }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

            except User.DoesNotExist:
                return Response({
                    'error': 'No existe una cuenta con este email',
                    'code': 'user_not_found'
                }, status=status.HTTP_404_NOT_FOUND)

        except Exception as e:
            logger.error(f"Error en ResendVerificationView: {str(e)}", exc_info=True)
            return Response({
                'error': 'Error interno del servidor',
                'code': 'server_error',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Obtener el perfil del usuario."""
        try:
            serializer = UserSerializer(request.user, context={'request': request})
            return Response(serializer.data)
        except Exception as e:
            return Response({
                'error': 'Error al obtener el perfil',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request):
        """Actualizar el perfil del usuario."""
        try:
            user = request.user
            serializer = UserSerializer(user, data=request.data, partial=True, context={'request': request})
            
            if serializer.is_valid():
                serializer.save()

                profile_task = user.tasks.filter(
                    task_type='profile',
                    status='pending'
                ).order_by('-created_at').first()

                if profile_task:
                    profile_task.complete_task()

                return Response({
                    'message': 'Perfil actualizado exitosamente',
                    'user': serializer.data,
                    'boost_awarded': float(profile_task.boost_reward) if profile_task else 0
                })
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                'error': 'Error al actualizar el perfil',
                'detail': str(e) if settings.DEBUG else None
            }, status=status.HTTP_400_BAD_REQUEST)
