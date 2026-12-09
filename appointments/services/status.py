from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from appointments.models import Appointment
from notifications.models import Notification
from notifications.services import notify_receptionists
from appointments.permissions import (
    has_role_permission,
    is_active_user,
)

from .audit import log_appointment_action
from .cancellation import cancel_appointment
from .common import no_show_is_due


_ALLOWED_TRANSITIONS = {
    Appointment.Status.BOOKED: {
        Appointment.Status.CHECKED_IN,
        Appointment.Status.CANCELLED,
        Appointment.Status.NO_SHOW,
    },
    Appointment.Status.CHECKED_IN: {
        Appointment.Status.IN_CONSULTATION,
    },
    Appointment.Status.IN_CONSULTATION: {
        Appointment.Status.COMPLETED,
    },
}


def _can_manage_transition(actor, appointment, new_status):
    if not is_active_user(actor):
        return False
    if actor.is_superuser:
        return True

    if new_status == Appointment.Status.CANCELLED:
        return (
            appointment.patient.user_id == actor.pk
            or has_role_permission(actor, "appointments", "cancel")
        )
    if new_status == Appointment.Status.CHECKED_IN:
        return has_role_permission(actor, "appointments", "check_in")
    if new_status in (
        Appointment.Status.IN_CONSULTATION,
        Appointment.Status.COMPLETED,
    ):
        is_own_doctor = appointment.doctor.user_id == actor.pk
        return (
            has_role_permission(actor, "appointments", "manage_status")
            or (
                is_own_doctor
                and has_role_permission(
                    actor,
                    "doctors",
                    "manage_appointments",
                )
            )
        )
    if new_status == Appointment.Status.NO_SHOW:
        is_own_doctor = appointment.doctor.user_id == actor.pk
        return (
            has_role_permission(actor, "appointments", "mark_no_show")
            or (
                is_own_doctor
                and has_role_permission(
                    actor,
                    "doctors",
                    "mark_no_show",
                )
            )
        )
    return False


def transition_appointment(*, appointment_id, new_status, actor):
    if new_status == Appointment.Status.CANCELLED:
        return cancel_appointment(
            appointment_id=appointment_id,
            actor=actor,
        )

    try:
        with transaction.atomic():
            appointment = Appointment.objects.select_for_update().select_related(
                "patient__user",
                "doctor__user",
            ).get(pk=appointment_id)
            allowed = _ALLOWED_TRANSITIONS.get(appointment.status, set())
            if new_status not in allowed:
                raise ValidationError({
                    "status": (
                        f"Cannot change status from {appointment.status} "
                        f"to {new_status}."
                    )
                })
            if not _can_manage_transition(actor, appointment, new_status):
                raise PermissionDenied()
            if (
                new_status == Appointment.Status.NO_SHOW
                and not no_show_is_due(appointment)
            ):
                raise ValidationError({
                    "status": "The appointment is not yet eligible for no-show."
                })

            appointment.status = new_status
            appointment.save(update_fields=["status"])
            log_appointment_action(actor, "status_changed", appointment)
            if new_status == Appointment.Status.CHECKED_IN:
                patient_name = (
                    f"{appointment.patient.user.first_name} "
                    f"{appointment.patient.user.last_name}".strip()
                )
                notify_receptionists(
                    title=f"Patient checked in (Token #{appointment.token_number})",
                    message=(
                        f"{patient_name} checked in for appointment with "
                        f"Dr. {appointment.doctor.user.first_name} "
                        f"{appointment.doctor.user.last_name}."
                    ).strip(),
                    notification_type=Notification.Type.APPOINTMENT_CHECKED_IN,
                    related_appointment=appointment,
                )
            return appointment
    except Appointment.DoesNotExist as exc:
        raise NotFound("Appointment not found.") from exc


def mark_no_show_if_due(appointment_id, now=None):
    with transaction.atomic():
        try:
            appointment = Appointment.objects.select_for_update().select_related(
                "doctor",
            ).get(pk=appointment_id)
        except Appointment.DoesNotExist:
            return False

        if (
            appointment.status != Appointment.Status.BOOKED
            or not no_show_is_due(appointment, now=now)
        ):
            return False

        appointment.status = Appointment.Status.NO_SHOW
        appointment.save(update_fields=["status"])
        log_appointment_action(None, "automatically_marked_no_show", appointment)
        return True
