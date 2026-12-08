from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from appointments.models import Appointment
from appointments.permissions import is_active_user

from .models import DoctorReview


def create_doctor_review(*, appointment_id, actor, rating, comment):
    try:
        with transaction.atomic():
            appointment = Appointment.objects.select_for_update().select_related(
                "patient__user",
            ).get(pk=appointment_id)
            if not is_active_user(actor):
                raise PermissionDenied()
            if appointment.patient.user_id != actor.pk:
                raise PermissionDenied(
                    "Only the patient associated with the appointment may review it."
                )
            if appointment.status != Appointment.Status.COMPLETED:
                raise ValidationError({
                    "appointment": (
                        "A review can only be submitted after completion."
                    )
                })
            if DoctorReview.objects.filter(appointment=appointment).exists():
                raise ValidationError({
                    "appointment": "This appointment has already been reviewed."
                })
            return DoctorReview.objects.create(
                appointment=appointment,
                rating=rating,
                comment=comment,
            )
    except Appointment.DoesNotExist as exc:
        raise NotFound("Appointment not found.") from exc
    except IntegrityError as exc:
        raise ValidationError({
            "appointment": "This appointment has already been reviewed."
        }) from exc
