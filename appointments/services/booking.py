from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.permissions import is_approved_active_user
from appointments.models import Appointment
from doctors.models import Doctor
from notifications.models import Notification
from notifications.services import create_notification, notify_receptionists
from patients.models import PatientProfile

from .availability import get_slot_availability
from .audit import log_appointment_action
from .common import AppointmentConflict, validate_appointment_date
from appointments.permissions import has_role_permission


def _patient_for_booking(actor, patient_id):
    own_patient = getattr(actor, "patient_profile", None)
    if patient_id is None:
        if own_patient is None:
            raise ValidationError({
                "patient": "Select a patient when booking on someone else's behalf."
            })
        patient_id = own_patient.pk
    elif (
        own_patient is not None
        and patient_id != own_patient.pk
        and not actor.is_superuser
        and not has_role_permission(actor, "appointments", "create")
        and not has_role_permission(
            actor,
            "appointments",
            "book_for_patient",
        )
    ):
        raise PermissionDenied("You can only book appointments for yourself.")
    return patient_id


def create_appointment(
    *,
    actor,
    doctor,
    date,
    start_time,
    reason,
    patient=None,
):
    patient_id = _patient_for_booking(actor, patient)
    validate_appointment_date(date)

    try:
        with transaction.atomic():
            locked_doctor = Doctor.objects.select_for_update().select_related(
                "user"
            ).get(pk=doctor)
            locked_patient = PatientProfile.objects.select_for_update(
                of=("self",)
            ).select_related(
                "user",
                "user__role",
            ).get(pk=patient_id)

            if not is_approved_active_user(locked_patient.user) or not (
                locked_patient.user.role
                and locked_patient.user.role.is_active
            ):
                raise ValidationError({
                    "patient": "The patient account is inactive."
                })
            if (
                not locked_doctor.is_available
                or not is_approved_active_user(locked_doctor.user)
                or not locked_doctor.user.role
                or not locked_doctor.user.role.is_active
            ):
                raise ValidationError({
                    "doctor": "The doctor is not currently available."
                })
            if locked_doctor.department_id is None or not locked_doctor.department.is_active:
                raise ValidationError({
                    "doctor": "The doctor must belong to an active department."
                })

            availability = get_slot_availability(locked_doctor, date)
            if availability.schedule is None:
                raise ValidationError({
                    "start_time": "The doctor has no active schedule for this date."
                })
            if locked_doctor.leaves.filter(leave_date=date).exists():
                raise ValidationError({
                    "date": "The doctor is unavailable on this date."
                })

            matching_slot = next(
                (
                    slot
                    for slot in availability.scheduled_slots
                    if slot[0] == start_time
                ),
                None,
            )
            if matching_slot is None:
                raise ValidationError({
                    "start_time": "Select a valid scheduled appointment slot."
                })

            if date == timezone.localdate() and start_time <= timezone.localtime().time().replace(
                tzinfo=None
            ):
                raise ValidationError({
                    "start_time": "Appointments cannot be booked in the past."
                })

            if matching_slot not in availability.available_slots:
                raise AppointmentConflict()

            patient_overlap = Appointment.objects.filter(
                patient=locked_patient,
                date=date,
                start_time__lt=matching_slot[1],
                end_time__gt=matching_slot[0],
            ).exclude(
                status__in=[
                    Appointment.Status.CANCELLED,
                    Appointment.Status.NO_SHOW,
                ]
            ).exists()
            if patient_overlap:
                raise AppointmentConflict(
                    "The patient already has an overlapping appointment."
                )

            last_token = Appointment.objects.filter(
                doctor=locked_doctor,
                date=date,
            ).aggregate(value=Max("token_number"))["value"] or 0
            appointment = Appointment.objects.create(
                patient=locked_patient,
                doctor=locked_doctor,
                date=date,
                start_time=matching_slot[0],
                end_time=matching_slot[1],
                token_number=last_token + 1,
                reason=reason,
                status=Appointment.Status.BOOKED,
                booked_by=actor,
            )
            log_appointment_action(actor, "booked", appointment)
            patient_name = (
                f"{locked_patient.user.first_name} "
                f"{locked_patient.user.last_name}".strip()
            )
            doctor_name = (
                f"{locked_doctor.user.first_name} "
                f"{locked_doctor.user.last_name}".strip()
            )
            notify_receptionists(
                title=f"Appointment #{appointment.token_number} booked",
                message=(
                    f"{patient_name} booked with Dr. {doctor_name} on "
                    f"{appointment.date} at {appointment.start_time}."
                ),
                notification_type=Notification.Type.APPOINTMENT_BOOKED,
                related_appointment=appointment,
            )
            create_notification(
                recipient=locked_patient.user,
                title="Appointment booked",
                message=(
                    f"Your appointment with Dr. {doctor_name} is booked for "
                    f"{appointment.date} at {appointment.start_time}."
                ),
                notification_type=Notification.Type.APPOINTMENT_BOOKED,
                related_appointment=appointment,
            )
            return appointment
    except Doctor.DoesNotExist as exc:
        raise NotFound("Doctor not found.") from exc
    except PatientProfile.DoesNotExist as exc:
        raise NotFound("Patient not found.") from exc
    except IntegrityError as exc:
        raise AppointmentConflict() from exc
