from .models import Notification


def notify(workspace, kind, message, dedupe_key=""):
    """Creates an alert, or adds to the unread one with the same key instead of making a new one."""
    if dedupe_key:
        existing = Notification.objects.filter(workspace=workspace, dedupe_key=dedupe_key, read=False).first()
        if existing:
            existing.count += 1
            existing.message = message
            existing.save(update_fields=["count", "message", "updated_at"])
            return existing
    return Notification.objects.create(workspace=workspace, kind=kind, message=message, dedupe_key=dedupe_key)
