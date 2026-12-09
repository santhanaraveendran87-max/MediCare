from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from appointments.models import Appointment
from notifications.models import Notification
from notifications.services import create_notification, notify_receptionists
from .audit import log_appointment_action
from .common import AppointmentConflict, cancellation_deadline
from appointments.permissions import has_role_permission, is_active_user


def cancel_appointment(*, appointment_id, actor):
    try:
        with transaction.atomic():
            appointment = Appointment.objects.select_for_update().select_related(
                "patient__user",
                "doctor__user",
            ).get(pk=appointment_id)

            if not is_active_user(actor):
                raise PermissionDenied()
            is_owner = appointment.patient.user_id == actor.pk
            can_cancel = has_role_permission(actor, "appointments", "cancel")
            if not is_owner and not can_cancel:
                raise PermissionDenied()

            if appointment.status != Appointment.Status.BOOKED:
                raise ValidationError({
                    "status": "Only booked appointments can be cancelled."
                })
            if not cancellation_deadline(appointment):
                raise ValidationError({
                    "appointment": (
                        "Cancellation is allowed at least two hours "
                        "before the appointment."
                    )
                })

            appointment.status = Appointment.Status.CANCELLED
            appointment.save(update_fields=["status"])
            log_appointment_action(actor, "cancelled", appointment)
            patient_name = (
                f"{appointment.patient.user.first_name} "
                f"{appointment.patient.user.last_name}".strip()
            )
            notify_receptionists(
                title=f"Appointment #{appointment.token_number} cancelled",
                message=(
                    f"Appointment for {patient_name} on {appointment.date} "
                    f"at {appointment.start_time} was cancelled."
                ),
                notification_type=Notification.Type.APPOINTMENT_CANCELLED,
                related_appointment=appointment,
            )
            create_notification(
                recipient=appointment.patient.user,
                title="Appointment cancelled",
                message=(
                    f"Your appointment on {appointment.date} at "
                    f"{appointment.start_time} was cancelled."
                ),
                notification_type=Notification.Type.APPOINTMENT_CANCELLED,
                related_appointment=appointment,
            )
            return appointment
    except Appointment.DoesNotExist as exc:
        raise NotFound("Appointment not found.") from exc
    except IntegrityError as exc:
        raise AppointmentConflict() from exc
