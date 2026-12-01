from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.contrib.auth import get_user_model
from .models import UserPlan
from .notifications import create_admin_notification
from django.utils import timezone
from datetime import timedelta

User = get_user_model()

@receiver(post_save, sender=User)
def create_user_plan(sender, instance, created, **kwargs):
    """Crea un plan Free automáticamente cuando un usuario se registra."""
    if not created:
        return

    create_admin_notification(
        event_type='user_registered',
        title='Nuevo usuario registrado',
        message=f'{instance.username} ({instance.email}) se registró en RiseMe.',
        user=instance,
    )

    try:
        plan = UserPlan.objects.create(
            user=instance,
            plan_name='Free',
            is_active=True
        )
    except Exception:
        return

    # Establecer periodo de prueba de 30 días para usuarios Free
    try:
        expiry = timezone.now() + timedelta(days=30)
        instance.plan_expiry_date = expiry
        instance.save(update_fields=['plan_expiry_date'])
    except Exception:
        # No fallar el registro por un problema menor en la fecha
        pass


@receiver(pre_save, sender=UserPlan)
def remember_previous_user_plan(sender, instance, **kwargs):
    if not instance.pk:
        instance._previous_plan_state = None
        return

    previous = sender.objects.filter(pk=instance.pk).values('plan_name', 'is_active').first()
    instance._previous_plan_state = previous


@receiver(post_save, sender=UserPlan)
def activate_user_plan(sender, instance, created, **kwargs):
    """Activa el plan y genera tareas cuando se crea o actualiza."""
    # Evitar recursión si la instancia está marcando que su propio
    # método `activate_plan` está guardando la instancia.
    if getattr(instance, '_suppress_activate', False):
        return

    # Sólo ejecutar la activación automáticamente cuando el UserPlan
    # se crea inicialmente y viene marcado como activo.
    if created and instance.is_active:
        try:
            instance.activate_plan()
        except Exception:
            return


@receiver(post_save, sender=UserPlan)
def notify_user_plan_activation(sender, instance, created, **kwargs):
    previous = getattr(instance, '_previous_plan_state', None)
    plan_changed = previous and previous['plan_name'] != instance.plan_name
    activated = previous and not previous['is_active'] and instance.is_active
    newly_created_paid_plan = created and instance.is_active and instance.plan_name != 'Free'

    if instance.is_active and (plan_changed or activated or newly_created_paid_plan):
        create_admin_notification(
            event_type='plan_activated',
            title='Plan activado',
            message=f'{instance.user.username} activó el plan {instance.plan_name}.',
            user=instance.user,
        )
