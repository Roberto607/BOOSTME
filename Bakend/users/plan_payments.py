import logging
import re
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from tronpy import Tron
from tronpy.exceptions import TransactionNotFound
from tronpy.providers import HTTPProvider

from .models import PlanPaymentInvoice, Transaction, User, UserPlan


logger = logging.getLogger(__name__)
TRANSFER_TOPIC = 'ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'


class PlanPaymentError(Exception):
    pass


class PaymentConfigurationError(PlanPaymentError):
    pass


class InvalidPaymentTransaction(PlanPaymentError):
    pass


def get_tron_payment_client():
    if not settings.TRON_RPC_URL:
        raise PaymentConfigurationError('La verificación de pagos TRON no está configurada.')
    if not settings.TRON_API_KEY:
        raise PaymentConfigurationError('Configura una API key de TronGrid para verificar pagos TRON.')
    if not 0 <= settings.TRON_USDT_DECIMALS <= 36:
        raise PaymentConfigurationError('La configuración de decimales USDT en TRON no es válida.')
    if settings.PLAN_PAYMENT_CONFIRMATIONS < 1:
        raise PaymentConfigurationError('La cantidad de confirmaciones de pago debe ser positiva.')

    try:
        provider = HTTPProvider(
            settings.TRON_RPC_URL,
            api_key=settings.TRON_API_KEY,
            timeout=10,
        )
        client = Tron(provider=provider, network='mainnet')
        if not client.is_address(settings.TRON_USDT_CONTRACT_ADDRESS):
            raise PaymentConfigurationError('La dirección del contrato USDT en TRON no es válida.')
        if not client.is_address(settings.TRON_PLAN_PAYMENT_ADDRESS):
            raise PaymentConfigurationError('La dirección receptora de pagos TRON no es válida.')
        return (
            client,
            client.to_base58check_address(settings.TRON_USDT_CONTRACT_ADDRESS),
            client.to_base58check_address(settings.TRON_PLAN_PAYMENT_ADDRESS),
        )
    except PaymentConfigurationError:
        raise
    except Exception as error:
        logger.warning('TRON payment RPC unavailable (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudo consultar la red TRON.') from error


def normalize_wallet_address(value):
    if not isinstance(value, str) or not Tron().is_address(value):
        raise ValueError('La dirección de wallet TRON no es válida.')
    return Tron.to_base58check_address(value)


def _strip_hex(value):
    if not isinstance(value, str):
        value = bytes(value).hex()
    return value[2:] if value.startswith('0x') else value


def _address_hex(address, client):
    return _strip_hex(client.to_hex_address(address))[-40:].lower()


def _payer_from_log(log, client):
    topics = log.get('topics') or []
    if len(topics) < 2:
        return ''
    topic = _strip_hex(topics[1]).lower()
    if not re.fullmatch(r'[0-9a-f]{64}', topic):
        return ''
    payer_hex = topic[-40:]
    if payer_hex == '0' * 40:
        return ''
    return client.to_base58check_address('41' + payer_hex)


def _log_matches_invoice(log, invoice, token_address, client):
    topics = log.get('topics') or []
    if len(topics) < 3:
        return False

    contract_hex = _strip_hex(log.get('address', '')).lower()
    expected_contract_hex = _address_hex(token_address, client)
    if contract_hex not in (expected_contract_hex, '41' + expected_contract_hex):
        return False

    if _strip_hex(topics[0]).lower() != TRANSFER_TOPIC:
        return False
    if _strip_hex(topics[2])[-40:].lower() != _address_hex(
        invoice.recipient_address,
        client,
    ):
        return False
    if invoice.payer_address and _payer_from_log(log, client) != invoice.payer_address:
        return False
    if not _payer_from_log(log, client):
        return False

    try:
        transferred_units = int(_strip_hex(log['data']), 16)
    except (KeyError, TypeError, ValueError):
        return False

    expected_units = int(
        Decimal(invoice.usdt_amount) * (Decimal(10) ** settings.TRON_USDT_DECIMALS)
    )
    return transferred_units == expected_units


def _activate_paid_plan(invoice, transaction_hash, payer_address):
    try:
        with transaction.atomic():
            locked_invoice = PlanPaymentInvoice.objects.select_for_update().get(pk=invoice.pk)
            if locked_invoice.status == 'confirmed':
                return locked_invoice

            if PlanPaymentInvoice.objects.filter(tx_hash=transaction_hash).exclude(
                pk=locked_invoice.pk
            ).exists() or Transaction.objects.filter(
                transaction_type='deposit',
                tx_hash=transaction_hash,
            ).exists():
                raise InvalidPaymentTransaction('Esta transacción ya fue utilizada.')

            locked_invoice.payer_address = payer_address
            locked_invoice.status = 'confirmed'
            locked_invoice.tx_hash = transaction_hash
            locked_invoice.confirmed_at = timezone.now()
            locked_invoice.save(
                update_fields=['payer_address', 'status', 'tx_hash', 'confirmed_at']
            )

            user = User.objects.select_for_update().get(pk=locked_invoice.user_id)
            user_plan, _ = UserPlan.objects.select_for_update().get_or_create(
                user=user,
                defaults={'plan_name': 'Free', 'is_active': False},
            )
            user_plan.plan_name = locked_invoice.plan_name
            user_plan.is_active = True
            user_plan.activate_plan()

            user.refresh_from_db()
            user.has_financial_activation = True
            user.is_active = True
            user.save(update_fields=['has_financial_activation', 'is_active'])

            Transaction.objects.create(
                user=user,
                transaction_type='deposit',
                status='completed',
                usdt_amount=locked_invoice.usdt_amount,
                user_wallet_address=payer_address,
                blockchain_network='tron',
                tx_hash=transaction_hash,
                tx_status='confirmed',
                description=f'Pago verificado del plan {locked_invoice.plan_name} en TRON.',
            )
            return locked_invoice
    except IntegrityError as error:
        if PlanPaymentInvoice.objects.filter(tx_hash=transaction_hash).exclude(
            pk=invoice.pk
        ).exists() or Transaction.objects.filter(
            transaction_type='deposit',
            tx_hash=transaction_hash,
        ).exists():
            raise InvalidPaymentTransaction('Esta transacción ya fue utilizada.') from error
        raise


def _check_submitted_transaction(invoice, client, token_address, latest_block):
    try:
        receipt = client.get_transaction_info(invoice.submitted_tx_hash)
    except TransactionNotFound:
        return invoice
    except Exception as error:
        logger.warning('Could not read TRON payment receipt (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudo consultar la transacción en TRON.') from error

    result = (receipt.get('receipt') or {}).get('result') or receipt.get('result')
    if not result:
        return invoice
    if result != 'SUCCESS':
        raise InvalidPaymentTransaction('La transacción en TRON no se completó correctamente.')

    transfer_log = next(
        (
            log for log in (receipt.get('log') or receipt.get('logs') or [])
            if _log_matches_invoice(log, invoice, token_address, client)
        ),
        None,
    )
    if transfer_log is None:
        raise InvalidPaymentTransaction(
            'La transacción no coincide con USDT TRC20, el importe y la dirección de depósito.'
        )

    payer_address = _payer_from_log(transfer_log, client)
    try:
        block_number = int(receipt['blockNumber'])
    except (KeyError, TypeError, ValueError) as error:
        raise PaymentConfigurationError('El recibo TRON no incluye un bloque válido.') from error
    if block_number <= invoice.start_block:
        raise InvalidPaymentTransaction('La transacción ocurrió antes de crear esta factura.')
    confirmations = latest_block - block_number + 1
    if confirmations < settings.PLAN_PAYMENT_CONFIRMATIONS:
        return invoice

    return _activate_paid_plan(
        invoice,
        invoice.submitted_tx_hash,
        payer_address,
    )


def check_plan_payment(invoice):
    if invoice.status == 'confirmed':
        return invoice
    if not invoice.submitted_tx_hash:
        return invoice

    client, token_address, _recipient_address = get_tron_payment_client()
    try:
        latest_block = client.get_latest_block_number()
    except Exception as error:
        logger.warning('Could not read TRON block height (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudo consultar el estado actual de TRON.') from error

    return _check_submitted_transaction(
        invoice,
        client,
        token_address,
        latest_block,
    )


def submit_plan_payment_transaction(invoice, transaction_hash):
    if not isinstance(transaction_hash, str) or not re.fullmatch(
        r'(?:0x)?[a-fA-F0-9]{64}',
        transaction_hash,
    ):
        raise ValueError('El hash de transacción TRON no es válido.')

    transaction_hash = transaction_hash[2:] if transaction_hash.startswith('0x') else transaction_hash
    transaction_hash = transaction_hash.lower()
    if not invoice.payer_address and not invoice.payment_screenshot:
        raise InvalidPaymentTransaction(
            'Adjunta la captura del comprobante antes de verificar el pago.'
        )
    if PlanPaymentInvoice.objects.filter(tx_hash=transaction_hash).exclude(
        pk=invoice.pk
    ).exists() or Transaction.objects.filter(
        transaction_type='deposit',
        tx_hash=transaction_hash,
    ).exists():
        raise InvalidPaymentTransaction('Esta transacción ya fue utilizada.')

    if invoice.status == 'confirmed':
        return invoice

    invoice.submitted_tx_hash = transaction_hash
    invoice.save(update_fields=['submitted_tx_hash'])
    return check_plan_payment(invoice)
