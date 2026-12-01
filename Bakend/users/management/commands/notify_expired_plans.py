from django.core.management.base import BaseCommand
from django.utils import timezone

from users.models import AdminNotification, User


class Command(BaseCommand):
    help = 'Crea notificaciones de admin para los planes vencidos.'

    def handle(self, *args, **options):
        now = timezone.now()
        expired_users = User.objects.filter(plan_expiry_date__lte=now)
        created_count = 0

        for user in expired_users.iterator():
            expiry_key = user.plan_expiry_date.isoformat()
            notification, created = AdminNotification.objects.get_or_create(
                dedupe_key=f'plan-expired:{user.pk}:{expiry_key}',
                defaults={
                    'event_type': 'plan_expired',
                    'title': 'Plan vencido',
                    'message': (
                        f'El plan {user.plan_name} de {user.username} '
                        f'venció el {timezone.localtime(user.plan_expiry_date):%d/%m/%Y %H:%M}.'
                    ),
                    'user': user,
                },
            )
            created_count += int(created)

        self.stdout.write(
            self.style.SUCCESS(f'Notificaciones nuevas de planes vencidos: {created_count}')
        )
