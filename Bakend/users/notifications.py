from .models import AdminNotification


def create_admin_notification(event_type, title, message, user=None, dedupe_key=None):
    return AdminNotification.objects.create(
        event_type=event_type,
        title=title,
        message=message,
        user=user,
        dedupe_key=dedupe_key,
    )
