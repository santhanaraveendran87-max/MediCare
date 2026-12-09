from django.contrib.auth import get_user_model

from accounts.models import AuditLog


def log_audit_event(
    *,
    actor=None,
    action,
    instance=None,
    model_name=None,
    object_id="",
    request=None,
    description="",
    changes=None,
):
    user_model = get_user_model()
    if actor is not None and not isinstance(actor, user_model):
        actor = None
    if actor is not None and not actor.is_authenticated:
        actor = None

    if instance is not None:
        model_name = instance._meta.label
        object_id = str(instance.pk)

    remote_addr = request.META.get("REMOTE_ADDR") if request else None
    return AuditLog.objects.create(
        user=actor,
        action=action,
        model_name=model_name or "system",
        object_id=object_id,
        description=description,
        changes=changes or {},
        ip_address=remote_addr or None,
    )
