import logging
import smtplib

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.db import DatabaseError, transaction
from django.utils import timezone

from accounts.models import User as AccountUser

from .models import Notification


logger = logging.getLogger(__name__)


def _send_notification_email(*, email, notification_type, notification_id):
    subjects = {
        Notification.Type.APPOINTMENT_BOOKED: "Appointment update from MediCare",
        Notification.Type.APPOINTMENT_CANCELLED: "Appointment update from MediCare",
        Notification.Type.APPOINTMENT_RESCHEDULED: "Appointment update from MediCare",
        Notification.Type.LAB_REPORT_READY: "Your laboratory report is ready",
        Notification.Type.INVOICE_CREATED: "Invoice update from MediCare",
        Notification.Type.PAYMENT_RECEIVED: "Payment update from MediCare",
    }
    try:
        sent_count = send_mail(
            subject=subjects.get(notification_type, "MediCare notification"),
            message=(
                "A new notification is available in your MediCare account. "
                "Sign in to view it securely."
            ),
            from_email=None,
            recipient_list=[email],
            fail_silently=False,
        )
    except (ImproperlyConfigured, OSError, smtplib.SMTPException):
        logger.exception(
            "Unable to send email for notification %s.",
            notification_id,
        )
        return
    if not sent_count:
        logger.warning(
            "Email backend did not send notification %s.",
            notification_id,
        )


def _schedule_notification_email(notification):
    transaction.on_commit(
        lambda: _send_notification_email(
            email=notification.recipient.email,
            notification_type=notification.notification_type,
            notification_id=notification.pk,
        )
    )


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
            notification = Notification.objects.create(
                recipient=recipient,
                title=title,
                message=message,
                notification_type=notification_type,
                related_appointment=related_appointment,
                related_invoice=related_invoice,
            )
            _schedule_notification_email(notification)
            return notification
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
            created_notifications = Notification.objects.bulk_create(notifications)
            for notification in created_notifications:
                _schedule_notification_email(notification)
            return created_notifications
    except DatabaseError:
        logger.warning(
            "Unable to persist receptionist notifications; continuing without failing caller.",
            exc_info=True,
        )
        return []


def notify_lab_report_ready(*, lab_order):
    appointment = lab_order.consultation.appointment
    recipient = appointment.patient.user
    title = "Laboratory report ready"
    message = (
        f"Your report for {lab_order.lab_test.name} is ready. "
        "Sign in to your MediCare account to view it securely."
    )
    try:
        with transaction.atomic():
            notification, created = Notification.objects.get_or_create(
                recipient=recipient,
                related_lab_order=lab_order,
                notification_type=Notification.Type.LAB_REPORT_READY,
                defaults={
                    "title": title,
                    "message": message,
                    "related_appointment": appointment,
                },
            )
            if created:
                _schedule_notification_email(notification)
            return notification
    except DatabaseError:
        logger.warning(
            "Unable to persist lab report ready notification for order %s.",
            lab_order.pk,
            exc_info=True,
        )
        return None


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
