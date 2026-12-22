from .models import AuditLog


def log(user, workspace, action, target=None, before=None, after=None):
    return AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        workspace=workspace,
        action=action,
        target_type=type(target).__name__ if target is not None else "",
        target_id=str(getattr(target, "pk", "")) if target is not None else "",
        before=before,
        after=after,
    )
