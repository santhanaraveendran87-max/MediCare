import logging

from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.utils import timezone

from accounts.models import User as AccountUser

from .models import Notification


logger = logging.getLogger(__name__)


def create_notification(
    *,
    recipient,
    title,
    message,
    notification_type=Notification.Type.GENERAL,
    related_appointment=None,
    related_invoice=None,
):
    try:
        with transaction.atomic():
            return Notification.objects.create(
                recipient=recipient,
                title=title,
                message=message,
                notification_type=notification_type,
                related_appointment=related_appointment,
                related_invoice=related_invoice,
            )
    except DatabaseError:
        logger.warning(
            "Unable to persist notification; continuing without failing caller.",
            exc_info=True,
        )
        return None


def notify_receptionists(
    *,
    title,
    message,
    notification_type=Notification.Type.GENERAL,
    related_appointment=None,
    related_invoice=None,
):
    User = get_user_model()
    recipients = list(
        User.objects.filter(
            is_active=True,
            registration_status=AccountUser.RegistrationStatus.APPROVED,
            role__is_active=True,
            role__name__iexact="Receptionist",
        )
    )
    if not recipients:
        return []
    notifications = [
        Notification(
            recipient=recipient,
            title=title,
            message=message,
            notification_type=notification_type,
            related_appointment=related_appointment,
            related_invoice=related_invoice,
        )
        for recipient in recipients
    ]
    try:
        with transaction.atomic():
            return Notification.objects.bulk_create(notifications)
    except DatabaseError:
        logger.warning(
            "Unable to persist receptionist notifications; continuing without failing caller.",
            exc_info=True,
        )
        return []


def mark_notification_read(*, notification):
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = timezone.now()
        notification.save(update_fields=["is_read", "read_at"])
    return notification


def mark_all_notifications_read(*, user):
    now = timezone.now()
    return Notification.objects.filter(
        recipient=user,
        is_read=False,
    ).update(is_read=True, read_at=now)
