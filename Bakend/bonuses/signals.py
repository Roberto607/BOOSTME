from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from users.notifications import create_admin_notification
from .models import UserBonus


@receiver(pre_save, sender=UserBonus)
def remember_previous_bonus_status(sender, instance, **kwargs):
    if not instance.pk:
        instance._previous_status = None
        return

    instance._previous_status = sender.objects.filter(pk=instance.pk).values_list(
        'status',
        flat=True,
    ).first()


@receiver(post_save, sender=UserBonus)
def notify_bonus_claim(sender, instance, created, **kwargs):
    previous_status = getattr(instance, '_previous_status', None)
    if not created and previous_status != 'claimed' and instance.status == 'claimed':
        create_admin_notification(
            event_type='bonus_claimed',
            title='Bono reclamado',
            message=(
                f'{instance.user.username} reclamó el bono '
                f'{instance.bonus_type.name} ({instance.amount} Rise).'
            ),
            user=instance.user,
        )
