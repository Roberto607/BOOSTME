from django.db import models
from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils import timezone
from django.utils.deconstruct import deconstructible
from decimal import Decimal
import uuid

MINIMUM_EARNED_FOR_WITHDRAWAL = Decimal('600.00')
WEEKLY_WITHDRAWAL_LIMIT = Decimal('600.00')


@deconstructible
class PrivatePlanReceiptStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


class User(AbstractUser):
    email = models.EmailField(unique=True)
    is_email_verified = models.BooleanField(default=False)
    paid_plan_access_exempt = models.BooleanField(default=False)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    terms_version = models.CharField(max_length=20, blank=True, default='')
    wallet_address = models.CharField(max_length=66, blank=True, null=True, unique=True)
    wallet_network = models.CharField(max_length=20, blank=True, null=True, default='polygon')
    is_wallet_verified = models.BooleanField(default=False)
    wallet_nonce = models.CharField(max_length=128, blank=True, null=True)
    wallet_nonce_created_at = models.DateTimeField(null=True, blank=True)

    # 📝 Información del perfil
    bio = models.TextField(blank=True, null=True)
    country = models.CharField(max_length=50, blank=True, null=True)
    city = models.CharField(max_length=50, blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True, null=True)
    photo = models.ImageField(upload_to='profile_photos/', blank=True, null=True)
    join_date = models.DateTimeField(auto_now_add=True, null=True, blank=True)



    # 💰 Balance en USDT (referencia global)
    balance = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))

    # 🪙 Sistema Rise
    boost_balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    purchased_boost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    earned_boost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    # 🔐 Estado financiero del usuario
    has_financial_activation = models.BooleanField(default=False)
    current_week_withdrawn = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    weekly_limit = models.DecimalField(max_digits=12, decimal_places=2, default=WEEKLY_WITHDRAWAL_LIMIT)

    # 🌟 Nivel o plan actual
    level = models.IntegerField(default=1)
    plan_name = models.CharField(max_length=50, default='Free')
    plan_expiry_date = models.DateTimeField(null=True, blank=True)

    # 🎯 Preferencias de tareas basadas en la encuesta inicial
    task_preferences = models.JSONField(default=dict, blank=True, null=True)

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['email']

    def __str__(self):
        return self.username

    @property
    def is_verified(self):
        return self.is_email_verified or self.is_wallet_verified

    @property
    def total_boost(self):
        return self.purchased_boost + self.earned_boost

    @property
    def can_access_paid_plans(self):
        return (
            self.paid_plan_access_exempt and
            not self.is_staff and
            not self.is_superuser
        )

    @property
    def weekly_withdrawal_cap(self):
        return WEEKLY_WITHDRAWAL_LIMIT

    @property
    def current_week_withdrawal_total(self):
        today = timezone.localdate()
        week_start = today - timezone.timedelta(days=today.weekday())
        return self.transactions.filter(
            transaction_type='withdrawal',
            tx_status__in=['pending_blockchain', 'confirmed'],
            created_at__date__gte=week_start,
        ).aggregate(total=models.Sum('boost_amount'))['total'] or Decimal('0.00')

    @property
    def can_withdraw(self):
        # No permitir retiros si el plan expiró y no tiene activación financiera (pago)
        not_expired = True
        try:
            if self.plan_expiry_date:
                not_expired = self.plan_expiry_date > timezone.now()
        except Exception:
            not_expired = True

        return (
            self.earned_boost > MINIMUM_EARNED_FOR_WITHDRAWAL and
            self.current_week_withdrawal_total < self.weekly_withdrawal_cap and
            (not_expired or self.has_financial_activation)
        )

    def save(self, *args, **kwargs):
        # Guardar una sola vez. Evitar llamadas dobles a super().save()
        # que causan inserciones duplicadas (IntegrityError).
        super().save(*args, **kwargs)


class AdminNotification(models.Model):
    EVENT_TYPES = [
        ('user_registered', 'Nuevo usuario'),
        ('plan_activated', 'Plan activado'),
        ('bonus_selected', 'Bono seleccionado'),
        ('bonus_claimed', 'Bono reclamado'),
        ('plan_expired', 'Plan vencido'),
    ]

    event_type = models.CharField(max_length=30, choices=EVENT_TYPES)
    title = models.CharField(max_length=150)
    message = models.TextField()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='admin_notifications',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)
    dedupe_key = models.CharField(max_length=120, unique=True, null=True, blank=True)

    class Meta:
        ordering = ('-created_at',)
        verbose_name = 'notificación'
        verbose_name_plural = 'notificaciones'

    def __str__(self):
        return self.title


class Transaction(models.Model):
    TRANSACTION_TYPES = [
        ('deposit', 'Depósito'),
        ('withdrawal', 'Retiro'),
        ('conversion', 'Conversión'),
        ('reward', 'Recompensa'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('completed', 'Completada'),
        ('failed', 'Fallida'),
        ('cancelled', 'Cancelada'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='transactions'
    )

    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    # 💰 Monto en USDT (para depósitos y retiros)
    usdt_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    # 🪙 Monto en Rise (para conversiones o tareas)
    boost_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    # 1 USDT = 400 Rise (100 Rise = 0.25 USDT).
    CONVERSION_RATE = Decimal('400.00')

    created_at = models.DateTimeField(default=timezone.now)
    description = models.TextField(blank=True, null=True)
    
    # 🔗 Datos de blockchain (para retiros en Polygon)
    user_wallet_address = models.CharField(max_length=66, blank=True, null=True)  # 0x...
    # Network donde enviar USDT: 'polygon', 'bsc', 'tron', 'omni'
    blockchain_network = models.CharField(max_length=20, default='polygon')
    tx_hash = models.CharField(max_length=66, blank=True, null=True)  # Hash de la transacción
    tx_status = models.CharField(
        max_length=20,
        choices=[
            ('pending_blockchain', 'Esperando confirmación blockchain'),
            ('confirmed', 'Confirmada en blockchain'),
            ('failed_blockchain', 'Fallida en blockchain'),
        ],
        blank=True,
        null=True
    )
    
    class Meta:
        db_table = 'transaction'

    def __str__(self):
        return f"{self.user.username} - {self.transaction_type} ({self.status})"

    def convert_usdt_to_boost(self):
        """Convierte USDT a Rise usando la tasa fija 1 USDT = 400 Rise."""
        # Asegurar que trabajamos con Decimal para evitar TypeError
        try:
            usdt = Decimal(str(self.usdt_amount))
        except Exception:
            usdt = Decimal(self.usdt_amount)
        self.boost_amount = usdt * self.CONVERSION_RATE
        return self.boost_amount

    def convert_boost_to_usdt(self):
        """Convierte Rise a USDT (para retiros simulados)."""
        try:
            boost = Decimal(str(self.boost_amount))
        except Exception:
            boost = Decimal(self.boost_amount)
        return boost / self.CONVERSION_RATE

    def complete_deposit(self):
        """Completa un depósito y activa al usuario si es su primero."""
        if self.transaction_type != 'deposit':
            return False

        self.status = 'completed'
        boost_generated = self.convert_usdt_to_boost()

        user = self.user
        # Asegurar tipos Decimal antes de operar con los balances
        try:
            usdt = Decimal(str(self.usdt_amount))
        except Exception:
            usdt = Decimal(self.usdt_amount)

        user.purchased_boost += boost_generated
        user.boost_balance += boost_generated
        user.balance += usdt
        self.usdt_amount = usdt

        # ✅ Activar cuenta si es el primer depósito
        if not user.has_financial_activation:
            user.has_financial_activation = True
            user.is_active = True

        user.save()
        self.save()
        return True

    def complete_withdrawal(self):
        """
        Procesa un retiro, enviando USDT realmente a la wallet del usuario en Polygon.
        """
        if self.transaction_type != 'withdrawal':
            return False

        user = self.user
        
        # Asegurar que `boost_amount` se maneje como Decimal
        try:
            boost_dec = Decimal(str(self.boost_amount))
        except Exception:
            boost_dec = Decimal(self.boost_amount)

        # Validar saldos
        if user.boost_balance < boost_dec:
            self.status = 'failed'
            self.description = "Saldo Rise insuficiente."
            self.save()
            return False

        if user.earned_boost < boost_dec:
            self.status = 'failed'
            self.description = "Solo puedes retirar Rise ganado por tareas."
            self.save()
            return False

        # Obtener wallet del usuario
        if not self.user_wallet_address:
            self.status = 'failed'
            self.description = "No hay dirección de wallet registrada."
            self.save()
            return False

        # Convertir Rise a USDT
        usdt_amount = boost_dec / self.CONVERSION_RATE
        
        # Enviar USDT según la red configurada para la transacción
        from users.blockchain import polygon_manager, bsc_manager, tron_manager

        network = (self.blockchain_network or 'polygon').lower()

        if network == 'polygon':
            manager = polygon_manager
        elif network == 'bsc':
            manager = bsc_manager
        elif network == 'tron':
            manager = tron_manager
        else:
            # Por ahora no soportamos retiros automáticos en Omni
            self.status = 'failed'
            self.description = f"Red '{network}' no soportada para retiros automáticos."
            self.save()
            return False

        if not manager:
            self.status = 'failed'
            self.description = "Blockchain manager no disponible para la red solicitada."
            self.save()
            return False

        result = manager.send_usdt(self.user_wallet_address, float(usdt_amount))
        
        if not result['success']:
            self.status = 'failed'
            self.description = f"Error en blockchain: {result['error']}"
            self.save()
            return False
        
        # Transacción enviada con éxito
        self.tx_hash = result['tx_hash']
        self.tx_status = 'pending_blockchain'
        
        # Actualizar balances del usuario
        user.boost_balance -= boost_dec
        user.earned_boost -= boost_dec
        user.current_week_withdrawn = user.current_week_withdrawal_total + boost_dec
        user.balance += usdt_amount

        self.boost_amount = boost_dec
        self.usdt_amount = usdt_amount
        self.status = 'pending'  # Pendiente de confirmación blockchain
        self.description = f"Retiro pendiente confirmación. TX: {result['tx_hash']}"

        # Activar financiero si es el primer retiro
        if not user.has_financial_activation:
            user.has_financial_activation = True
            user.is_active = True

        user.save()
        self.save()
        return True

class UserPlan(models.Model):
    PLAN_CHOICES = [
        ('Free', 'Free'),
        ('Starter', 'Starter'),
        ('Pro', 'Pro'),
        ('Elite', 'Elite'),
        ('Max', 'Max'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='user_plan'
    )
    plan_name = models.CharField(max_length=50, choices=PLAN_CHOICES)
    daily_tasks = models.IntegerField(default=3)
    bonus_percentage = models.IntegerField(default=0)
    weekly_withdrawal_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=WEEKLY_WITHDRAWAL_LIMIT,
    )
    price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    is_active = models.BooleanField(default=False)
    daily_tasks_generated_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'user_plan'

    def __str__(self):
        return f"{self.user.username} - {self.plan_name}"

    def activate_plan(self):
        """Activa el plan y establece la fecha de expiración."""
        self.is_active = True
        self.updated_at = timezone.now()
        plan_settings = {
            'Free': {'daily_tasks': 3, 'bonus_percentage': 0, 'price': 0},
            'Starter': {'daily_tasks': 5, 'bonus_percentage': 5, 'price': 7},
            'Pro': {'daily_tasks': 8, 'bonus_percentage': 10, 'price': 16.99},
            'Elite': {'daily_tasks': 12, 'bonus_percentage': 20, 'price': 23.99},
            'Max': {'daily_tasks': 16, 'bonus_percentage': 25, 'price': 30.99},
        }
        config = dict(plan_settings.get(self.plan_name, plan_settings['Free']))
        from plan.models import PlanDefinition
        definition = PlanDefinition.objects.filter(name=self.plan_name, is_active=True).first()
        if definition:
            config.update({
                'daily_tasks': definition.daily_tasks,
                'bonus_percentage': definition.bonus_percentage,
                'price': definition.price,
            })

        self.daily_tasks = config['daily_tasks']
        self.bonus_percentage = config['bonus_percentage']
        self.weekly_withdrawal_limit = WEEKLY_WITHDRAWAL_LIMIT
        self.price = Decimal(str(config['price']))
        self.daily_tasks_generated_on = None

        if self.plan_name != 'Free':
            self.user.plan_expiry_date = timezone.now() + timezone.timedelta(days=30)
        self.user.plan_name = self.plan_name
        
        # Evitar que el post_save dispare de nuevo `activate_user_plan`
        # durante este guardado: marcamos un flag temporal en la
        # instancia que la señal comprueba.
        self._suppress_activate = True
        try:
            self.save()
        finally:
            if hasattr(self, '_suppress_activate'):
                delattr(self, '_suppress_activate')

        self.user.save()


class PlanPaymentInvoice(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('confirmed', 'Confirmado'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='plan_payment_invoices',
    )
    plan_name = models.CharField(max_length=50, choices=UserPlan.PLAN_CHOICES)
    usdt_amount = models.DecimalField(max_digits=12, decimal_places=2)
    payer_address = models.CharField(max_length=42, blank=True, default='')
    recipient_address = models.CharField(max_length=42)
    start_block = models.PositiveBigIntegerField()
    last_scanned_block = models.PositiveBigIntegerField()
    submitted_tx_hash = models.CharField(max_length=66, blank=True, null=True)
    tx_hash = models.CharField(max_length=66, unique=True, blank=True, null=True)
    payment_screenshot = models.ImageField(
        upload_to='plan_payment_receipts/',
        storage=PrivatePlanReceiptStorage(),
        blank=True,
        null=True,
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'users_plan_payment_invoice'
        ordering = ('-created_at',)

    def __str__(self):
        return f'{self.user.username} - {self.plan_name} ({self.status})'
