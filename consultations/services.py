from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from appointments.models import Appointment

from .models import Consultation


def _can_consult(actor):
    if actor.is_superuser:
        return True
    role = getattr(actor, "role", None)
    return bool(role and role.is_active and role.permissions.filter(
        module="consultations", action="create"
    ).exists())


def create_consultation(*, appointment_id, actor, **data):
    if not _can_consult(actor):
        raise PermissionDenied()
    with transaction.atomic():
        try:
            appointment = Appointment.objects.select_for_update().select_related(
                "patient__user", "doctor__user"
            ).get(pk=appointment_id)
        except Appointment.DoesNotExist as exc:
            raise NotFound("Appointment not found.") from exc
        if appointment.doctor.user_id != actor.pk:
            raise PermissionDenied("Only the assigned doctor can start this consultation.")
        if appointment.doctor.leaves.filter(leave_date=appointment.date).exists():
            raise ValidationError({"appointment": "The doctor is on leave for this appointment date."})
        if appointment.status not in (Appointment.Status.CHECKED_IN, Appointment.Status.IN_CONSULTATION):
            raise ValidationError({"appointment": "The appointment is not ready for consultation."})
        if Consultation.objects.filter(appointment=appointment).exists():
            raise ValidationError({"appointment": "A consultation already exists for this appointment."})
        consultation = Consultation.objects.create(appointment=appointment, **data)
        if appointment.status == Appointment.Status.CHECKED_IN:
            appointment.status = Appointment.Status.IN_CONSULTATION
            appointment.save(update_fields=["status"])
        return consultation


def update_consultation(*, consultation_id, actor, data):
    with transaction.atomic():
        try:
            consultation = Consultation.objects.select_for_update().select_related(
                "appointment__doctor__user"
            ).get(pk=consultation_id)
        except Consultation.DoesNotExist as exc:
            raise NotFound("Consultation not found.") from exc
        if consultation.appointment.doctor.user_id != actor.pk and not actor.is_superuser:
            raise PermissionDenied()
        for field, value in data.items():
            setattr(consultation, field, value)
        consultation.save(update_fields=[*data.keys(), "updated_at"])
        return consultation


def complete_consultation(*, consultation_id, actor):
    with transaction.atomic():
        try:
            consultation = Consultation.objects.select_for_update().select_related(
                "appointment__doctor__user"
            ).get(pk=consultation_id)
        except Consultation.DoesNotExist as exc:
            raise NotFound("Consultation not found.") from exc
        appointment = Appointment.objects.select_for_update().get(pk=consultation.appointment_id)
        if appointment.doctor.user_id != actor.pk and not actor.is_superuser:
            raise PermissionDenied()
        if appointment.status != Appointment.Status.IN_CONSULTATION:
            raise ValidationError({"appointment": "Only an active consultation can be completed."})
        appointment.status = Appointment.Status.COMPLETED
        appointment.save(update_fields=["status"])
        consultation.refresh_from_db()
        return consultation
