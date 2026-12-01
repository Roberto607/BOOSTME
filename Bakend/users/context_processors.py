from django.urls import reverse

from .models import AdminNotification


def admin_notifications(request):
    if not getattr(getattr(request, 'user', None), 'is_staff', False):
        return {}

    return {
        'admin_notifications_unread_count': AdminNotification.objects.filter(is_read=False).count(),
        'admin_recent_notifications': AdminNotification.objects.select_related('user')[:5],
        'admin_notifications_url': reverse('admin:users_adminnotification_changelist'),
    }
