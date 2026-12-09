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

from .audit import log_appointment_action
from .availability import get_slot_availability
from .common import AppointmentConflict, cancellation_deadline, validate_appointment_date
from appointments.permissions import has_role_permission, is_active_user


def reschedule_appointment(*, appointment_id, date, start_time, actor):
    validate_appointment_date(date)
    try:
        with transaction.atomic():
            current = Appointment.objects.select_for_update().get(
                pk=appointment_id
            )
            if not is_active_user(actor):
                raise PermissionDenied()
            is_owner = current.patient.user_id == actor.pk
            can_reschedule = has_role_permission(
                actor,
                "appointments",
                "reschedule",
            )
            if not is_owner and not can_reschedule:
                raise PermissionDenied()
            if current.status != Appointment.Status.BOOKED:
                raise ValidationError({
                    "status": "Only booked appointments can be rescheduled."
                })
            if not cancellation_deadline(current):
                raise ValidationError({
                    "appointment": (
                        "Rescheduling is allowed at least two hours "
                        "before the appointment."
                    )
                })

            doctor = Doctor.objects.select_for_update().select_related(
                "user"
            ).get(pk=current.doctor_id)
            patient = PatientProfile.objects.select_for_update(
                of=("self",)
            ).select_related(
                "user",
                "user__role",
            ).get(pk=current.patient_id)

            if not is_approved_active_user(patient.user) or not (
                patient.user.role and patient.user.role.is_active
            ):
                raise ValidationError({
                    "patient": "The patient account is inactive."
                })
            if (
                not doctor.is_available
                or not is_approved_active_user(doctor.user)
                or not doctor.user.role
                or not doctor.user.role.is_active
            ):
                raise ValidationError({
                    "doctor": "The doctor is not currently available."
                })
            if doctor.department_id is None or not doctor.department.is_active:
                raise ValidationError({
                    "doctor": "The doctor must belong to an active department."
                })

            availability = get_slot_availability(
                doctor,
                date,
                exclude_appointment_id=current.pk,
            )
            if availability.schedule is None:
                raise ValidationError({
                    "start_time": "The doctor has no active schedule for this date."
                })
            if doctor.leaves.filter(leave_date=date).exists():
                raise ValidationError({
                    "date": "The doctor is unavailable on this date."
                })

            slot = next(
                (
                    item
                    for item in availability.scheduled_slots
                    if item[0] == start_time
                ),
                None,
            )
            if slot is None:
                raise ValidationError({
                    "start_time": "Select a valid scheduled appointment slot."
                })
            if date == timezone.localdate() and start_time <= timezone.localtime().time().replace(
                tzinfo=None
            ):
                raise ValidationError({
                    "start_time": "Appointments cannot be booked in the past."
                })
            if slot not in availability.available_slots:
                raise AppointmentConflict()

            overlap = Appointment.objects.filter(
                patient=patient,
                date=date,
                start_time__lt=slot[1],
                end_time__gt=slot[0],
            ).exclude(
                pk=current.pk,
            ).exclude(
                status__in=[
                    Appointment.Status.CANCELLED,
                    Appointment.Status.NO_SHOW,
                ]
            ).exists()
            if overlap:
                raise AppointmentConflict(
                    "The patient already has an overlapping appointment."
                )

            previous_date = current.date
            current.date = date
            current.start_time = slot[0]
            current.end_time = slot[1]
            if previous_date != date:
                last_token = Appointment.objects.filter(
                    doctor=doctor,
                    date=date,
                ).exclude(pk=current.pk).aggregate(
                    value=Max("token_number")
                )["value"] or 0
                current.token_number = last_token + 1
            current.save(
                update_fields=[
                    "date",
                    "start_time",
                    "end_time",
                    "token_number",
                ]
            )
            log_appointment_action(actor, "rescheduled", current)
            patient_name = (
                f"{patient.user.first_name} {patient.user.last_name}".strip()
            )
            notify_receptionists(
                title=f"Appointment #{current.token_number} rescheduled",
                message=(
                    f"Appointment for {patient_name} moved to {current.date} "
                    f"at {current.start_time}."
                ),
                notification_type=Notification.Type.APPOINTMENT_RESCHEDULED,
                related_appointment=current,
            )
            create_notification(
                recipient=patient.user,
                title="Appointment rescheduled",
                message=(
                    f"Your appointment was moved to {current.date} at "
                    f"{current.start_time}."
                ),
                notification_type=Notification.Type.APPOINTMENT_RESCHEDULED,
                related_appointment=current,
            )
            return current
    except Appointment.DoesNotExist as exc:
        raise NotFound("Appointment not found.") from exc
    except Doctor.DoesNotExist as exc:
        raise NotFound("Doctor not found.") from exc
    except PatientProfile.DoesNotExist as exc:
        raise NotFound("Patient not found.") from exc
    except IntegrityError as exc:
        raise AppointmentConflict() from exc
