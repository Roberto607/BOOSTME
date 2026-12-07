from rest_framework import serializers
from .models import User, UserPlan, WEEKLY_WITHDRAWAL_LIMIT, Transaction
from referrals.models import ReferralSystem
from django.utils import timezone
from django.contrib.auth import authenticate  # ← Importar authenticate aquí
from django.conf import settings
import re
from decimal import Decimal

class UserPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserPlan
        fields = [
            'plan_name',
            'daily_tasks',
            'bonus_percentage',
            'weekly_withdrawal_limit',
            'price',
            'is_active',
            'created_at',
            'updated_at'
        ]


class PlanPaymentReceiptSerializer(serializers.Serializer):
    screenshot = serializers.ImageField()

    def validate_screenshot(self, screenshot):
        if screenshot.size > 5 * 1024 * 1024:
            raise serializers.ValidationError('La captura no puede superar los 5 MB.')
        return screenshot


class UserSerializer(serializers.ModelSerializer):
    user_plan = UserPlanSerializer(read_only=True)
    referral_code = serializers.SerializerMethodField()
    can_access_paid_plans = serializers.SerializerMethodField()
    weekly_limit = serializers.SerializerMethodField()
    current_week_withdrawn = serializers.SerializerMethodField()
    total_boost = serializers.SerializerMethodField()
    photo_url = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    is_verified = serializers.SerializerMethodField()
    join_date = serializers.DateTimeField(format='%Y-%m-%d', read_only=True)

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'full_name',
            'bio',
            'country',
            'city',
            'phone',
            'photo',
            'photo_url',
            'join_date',
            'is_email_verified',
            'is_wallet_verified',
            'wallet_address',
            'wallet_network',
            'is_verified',
            'has_financial_activation',
            'balance',
            'boost_balance',
            'purchased_boost',
            'earned_boost',
            'total_boost',
            'weekly_limit',
            'current_week_withdrawn',
            'level',
            'is_active',
            'plan_name',
            'plan_expiry_date',
            'referral_code',
            'can_access_paid_plans',

            'user_plan'
        ]
        read_only_fields = [
            'id',
            'username',
            'email',
            'join_date',
            'is_email_verified',
            'balance',
            'boost_balance',
            'purchased_boost',
            'earned_boost',
            'total_boost',
            'weekly_limit',
            'current_week_withdrawn',
            'is_active',
            'plan_name',
            'plan_expiry_date',

        ]

    def get_total_boost(self, obj):
        return float(obj.purchased_boost + obj.earned_boost)

    def get_is_verified(self, obj):
        return obj.is_verified

    def get_referral_code(self, obj):
        referral_system, _ = ReferralSystem.objects.get_or_create(user=obj)
        return referral_system.referral_code

    def get_can_access_paid_plans(self, obj):
        return obj.can_access_paid_plans

    def get_weekly_limit(self, obj):
        return obj.weekly_withdrawal_cap

    def get_current_week_withdrawn(self, obj):
        return obj.current_week_withdrawal_total

    def get_photo_url(self, obj):
        if obj.photo:
            # Construir URL que sea accesible desde el navegador cliente
            # Usar localhost:8000 para desarrollo local, o configurar via BACKEND_URL
            backend_url = getattr(settings, 'BACKEND_URL', 'http://localhost:8000')
            return f"{backend_url}{obj.photo.url}"
        return None

    def get_full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip()

    def validate_email(self, value):
        request = self.context.get('request')
        if request is None:
            return value
        user = request.user
        if User.objects.filter(email=value).exclude(pk=user.pk).exists():
            raise serializers.ValidationError("Este email ya está en uso.")
        return value

    def validate_username(self, value):
        request = self.context.get('request')
        if request is None:
            return value
        user = request.user
        if User.objects.filter(username=value).exclude(pk=user.pk).exists():
            raise serializers.ValidationError("Este nombre de usuario ya está en uso.")
        return value

    def validate_phone(self, value):
        if value and not value.isdigit():
            raise serializers.ValidationError("El teléfono debe contener solo números.")
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Convertir campos decimales a float para mejor manejo en el frontend
        decimal_fields = [
            'boost_balance',
            'purchased_boost',
            'earned_boost',
            'weekly_limit',
            'current_week_withdrawn'
        ]
        for field in decimal_fields:
            if data.get(field) is not None:
                data[field] = float(data[field])
        return data


def generate_registration_username(email):
    base_username = re.sub(r'[^a-zA-Z0-9_]', '', email.split('@', 1)[0])[:20] or 'usuario'
    if len(base_username) < 3:
        base_username = f'user_{base_username}'[:20]

    username = base_username
    suffix = 1
    while User.objects.filter(username__iexact=username).exists():
        suffix += 1
        suffix_text = str(suffix)
        username = f'{base_username[:20 - len(suffix_text)]}{suffix_text}'
    return username


TERMS_VERSION = '1.0'


class RegisterSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    password2 = serializers.CharField(write_only=True)
    accepted_terms = serializers.BooleanField(write_only=True, required=True)
    referral_code = serializers.CharField(max_length=20, required=False, allow_blank=True, write_only=True)

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'password', 'password2', 'accepted_terms', 'referral_code')

    def validate_accepted_terms(self, value):
        if not value:
            raise serializers.ValidationError('Debes aceptar los términos y condiciones para crear una cuenta.')
        return value

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError({'password2': 'Las contraseñas no coinciden.'})

        password = data['password']
        if not re.search(r'[A-Z]', password):
            raise serializers.ValidationError({'password': 'La contraseña debe contener al menos una letra mayúscula.'})
        if not re.search(r'[a-z]', password):
            raise serializers.ValidationError({'password': 'La contraseña debe contener al menos una letra minúscula.'})
        if not re.search(r'[0-9]', password):
            raise serializers.ValidationError({'password': 'La contraseña debe contener al menos un número.'})

        return data

    def validate_email(self, value):
        normalized_email = value.strip().lower()
        if User.objects.filter(email__iexact=normalized_email).exists():
            raise serializers.ValidationError('Ya existe una cuenta con este email.')
        return normalized_email

    def validate_referral_code(self, value):
        referral_code = value.strip().upper()
        if referral_code and not ReferralSystem.objects.filter(referral_code=referral_code).exists():
            raise serializers.ValidationError('El código de referido no es válido.')
        return referral_code

    def create(self, validated_data):
        validated_data.pop('password2')
        validated_data.pop('accepted_terms')
        referral_code = validated_data.pop('referral_code', '')
        referrer_system = None
        if referral_code:
            referrer_system = ReferralSystem.objects.select_related('user').get(
                referral_code=referral_code
            )
        validated_data['username'] = generate_registration_username(validated_data['email'])
        try:
            # Intentar crear el usuario usando create_user estándar
            user = User.objects.create_user(
                username=validated_data['username'],
                email=validated_data['email'],
                password=validated_data['password'],
                first_name=validated_data['first_name'],
                last_name=validated_data['last_name'],
                is_active=True,
                is_email_verified=True,
                terms_accepted_at=timezone.now(),
                terms_version=TERMS_VERSION,
                has_financial_activation=False,
                wallet_address=None,
                wallet_network=None,
            )
        except RecursionError as e:
            # Si hay recursión, intentar crear el usuario de forma manual
            user = User(
                username=validated_data['username'],
                email=validated_data['email'],
                first_name=validated_data['first_name'],
                last_name=validated_data['last_name'],
                terms_accepted_at=timezone.now(),
                terms_version=TERMS_VERSION,
                wallet_address=None,
                wallet_network=None,
                is_active=True,
                is_email_verified=True,
                has_financial_activation=False
            )
            user.set_password(validated_data['password'])
            user.save()

        user_referral_system, referral_created = ReferralSystem.objects.get_or_create(
            user=user,
            defaults={'referred_by': referrer_system.user if referrer_system else None},
        )
        if referrer_system and user_referral_system.referred_by_id != referrer_system.user_id:
            user_referral_system.referred_by = referrer_system.user
            user_referral_system.save(update_fields=['referred_by', 'updated_at'])
        if referrer_system and referral_created:
            referrer_system.referral_count += 1
            referrer_system.save(update_fields=['referral_count', 'updated_at'])
        return user

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField()
    remember_me = serializers.BooleanField(default=False)

    def validate(self, data):
        username = data.get('username')
        password = data.get('password')

        if not username or not password:
            raise serializers.ValidationError("Usuario y contraseña son requeridos")

        user = authenticate(username=username, password=password)
        if not user:
            raise serializers.ValidationError("Usuario o contraseña incorrectos")

        if not user.is_verified:
            raise serializers.ValidationError("Cuenta no verificada")

        # Devuelve estado completo del usuario
        return UserSerializer(user).data

class WithdrawSerializer(serializers.Serializer):
    boost_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    wallet_address = serializers.CharField(max_length=66, required=True)

    def validate_boost_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("El monto de retiro debe ser mayor a 0")
        return value

    def validate_wallet_address(self, value):
        if not value.startswith('0x'):
            raise serializers.ValidationError("La dirección debe comenzar con '0x'")
        if len(value) != 42:
            raise serializers.ValidationError("La dirección debe tener 42 caracteres")
        try:
            int(value[2:], 16)
        except ValueError:
            raise serializers.ValidationError("La dirección debe ser hexadecimal")
        return value

class ActivatePlanSerializer(serializers.Serializer):
    email = serializers.EmailField()
    plan = serializers.CharField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)

    def validate_plan(self, value):
        valid_plans = ['Free', 'Starter', 'Pro', 'Elite', 'Max']
        if value not in valid_plans:
            raise serializers.ValidationError("Plan no válido")
        return value

    def validate(self, data):
        plan = data.get('plan')
        amount = data.get('amount', 0)

        if plan != 'Free':
            user = User.objects.filter(email__iexact=data.get('email', '')).first()
            if not user or not user.can_access_paid_plans:
                raise serializers.ValidationError(
                    'Los planes pagos están pausados hasta verificar el pago en el servidor.'
                )
        if plan != 'Free' and amount < 0:
            raise serializers.ValidationError("El monto no puede ser negativo para planes pagos")
        return data

    def save(self):
        plan_name = self.validated_data['plan']
        amount = self.validated_data.get('amount', 0)
        email = self.validated_data['email']

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            raise serializers.ValidationError("No existe una cuenta con este email")

        if not user.is_verified:
            raise serializers.ValidationError("Por favor, verifica tu cuenta antes de continuar")

        if user.has_financial_activation:
            raise serializers.ValidationError("Ya tienes un plan activo")

        user_plan, created = UserPlan.objects.get_or_create(user=user)

        # Configuración de planes
        plans_config = {
            'Free': {'daily_tasks': 3, 'bonus': 0},
            'Starter': {'daily_tasks': 5, 'bonus': 5},
            'Pro': {'daily_tasks': 8, 'bonus': 10},
            'Elite': {'daily_tasks': 12, 'bonus': 20},
            'Max': {'daily_tasks': 16, 'bonus': 25}
        }

        # Actualizar plan
        config = plans_config[plan_name]
        user_plan.plan_name = plan_name
        user_plan.daily_tasks = config['daily_tasks']
        user_plan.bonus_percentage = config['bonus']
        user_plan.weekly_withdrawal_limit = WEEKLY_WITHDRAWAL_LIMIT
        user_plan.price = amount
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.updated_at = timezone.now()

        # Activar cuenta
        user.has_financial_activation = True
        user.is_active = True
        user.plan_name = plan_name

        # Boost para planes pagos
        boost_added = Decimal('0')
        if amount > 0:
            boost_added = amount * Transaction.CONVERSION_RATE
            user.purchased_boost += boost_added
            user.boost_balance += boost_added
            Transaction.objects.create(
                user=user,
                transaction_type='deposit',
                usdt_amount=amount,
                boost_amount=boost_added,
                description=f'Activación plan {plan_name}'
            )

        # Fecha de expiración
        if plan_name != 'Free':
            user.plan_expiry_date = timezone.now() + timezone.timedelta(days=30)

        user.save()
        user_plan.save()

        return {
            'message': f'Plan {plan_name} activado exitosamente',
            'user': UserSerializer(user).data,
            'boost_added': float(boost_added)
        }
