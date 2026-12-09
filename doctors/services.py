from datetime import timedelta

from django.utils import timezone
from django.apps import apps
from django.db.models import Avg
from django.core.exceptions import FieldError

from accounts.permissions import is_approved_active_user
from .models import DoctorLeave
from reviews.models import DoctorReview


def is_doctor_on_leave(doctor, date):
    return DoctorLeave.objects.filter(
        doctor=doctor,
        leave_date=date,
    ).exists()


def get_doctor_schedule_for_date(doctor, date):
    return doctor.schedules.filter(
        day_of_week=date.weekday(),
        is_active=True,
    ).first()


def is_doctor_available(doctor, date, time=None):
    if not doctor.is_available:
        return False
    if doctor.department_id is None or not doctor.department.is_active:
        return False
    if (
        not is_approved_active_user(doctor.user)
        or not doctor.user.role
        or not doctor.user.role.is_active
    ):
        return False
    if is_doctor_on_leave(doctor, date):
        return False

    schedule = get_doctor_schedule_for_date(doctor, date)
    if schedule is None:
        return False
    if time is None:
        return True
    return schedule.start_time <= time <= schedule.end_time


def get_available_slots(doctor, date, duration_minutes=None):
    from appointments.services.availability import get_slot_availability

    availability = get_slot_availability(
        doctor,
        date,
        slot_duration_minutes=duration_minutes,
    )
    return [start for start, _ in availability.available_slots]


def _model_field_names(model):
    return {field.name for field in model._meta.get_fields()}


def _first_field(model, candidates):
    names = _model_field_names(model)
    return next((name for name in candidates if name in names), None)


def get_doctor_dashboard(doctor):
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    first_name = getattr(doctor.user, "first_name", "") or ""
    last_name = getattr(doctor.user, "last_name", "") or ""
    doctor_name = " ".join(part for part in (first_name, last_name) if part)
    if not doctor_name:
        doctor_name = getattr(doctor.user, "email", "") or f"Doctor {doctor.id}"

    result = {
        "doctor_id": doctor.id,
        "doctor_name": doctor_name,
        "today_appointments": None,
        "today_appointment_count": None,
        "weekly_completed_appointment_count": None,
        "average_rating": None,
        "upcoming_appointments": [],
        "pending_consultations": 0,
        "pending_prescriptions": 0,
        "pending_laboratory_orders": 0,
        "completed_laboratory_reports": 0,
        "follow_ups": [],
        "statistics_status": {
            "today_appointments": "unavailable",
            "weekly_completed_appointments": "unavailable",
            "average_rating": "unavailable",
        },
    }

    try:
        appointment_model = apps.get_model("appointments", "Appointment")
    except LookupError:
        appointment_model = None

    if appointment_model is not None:
        names = _model_field_names(appointment_model)
        if "id" in names:
            doctor_field = _first_field(
                appointment_model,
                ("doctor", "doctor_profile", "assigned_doctor"),
            )
            date_field = _first_field(
                appointment_model,
                ("appointment_date", "date", "scheduled_date", "start_date"),
            )
            status_field = _first_field(
                appointment_model,
                ("status", "appointment_status"),
            )
            time_field = _first_field(
                appointment_model,
                ("appointment_time", "time", "start_time"),
            )
            patient_field = _first_field(
                appointment_model,
                ("patient", "patient_profile"),
            )

            if doctor_field and date_field:
                try:
                    todays = appointment_model.objects.filter(
                        **{f"{doctor_field}_id": doctor.id,
                           date_field: today}
                    )

                    appointment_rows = []
                    for appointment in todays.select_related(*filter(
                        None,
                        (patient_field,),
                    )):
                        patient = getattr(appointment, patient_field, None) if patient_field else None
                        patient_name = ""
                        patient_id = None
                        if patient is not None:
                            patient_id = getattr(patient, "pk", None)
                            user = getattr(patient, "user", None)
                            if user is not None:
                                patient_first = getattr(user, "first_name", "") or ""
                                patient_last = getattr(user, "last_name", "") or ""
                                patient_name = " ".join(
                                    part
                                    for part in (patient_first, patient_last)
                                    if part
                                )
                                if not patient_name:
                                    patient_name = getattr(user, "email", "") or ""
                            elif hasattr(patient, "name"):
                                patient_name = patient.name

                        appointment_time = (
                            getattr(appointment, time_field)
                            if time_field
                            else None
                        )
                        appointment_status = (
                            getattr(appointment, status_field)
                            if status_field
                            else None
                        )
                        appointment_rows.append({
                            "appointment_id": appointment.pk,
                            "patient_id": patient_id,
                            "patient_name": patient_name or None,
                            "time": appointment_time,
                            "status": appointment_status,
                        })

                    result["today_appointments"] = appointment_rows
                    result["today_appointment_count"] = len(appointment_rows)
                    result["statistics_status"]["today_appointments"] = "available"

                    if status_field:
                        status_choices = getattr(
                            appointment_model._meta.get_field(status_field),
                            "choices",
                            (),
                        )
                        completed_status = next(
                            (
                                value
                                for value, _ in status_choices
                                if str(value).casefold() == "completed"
                            ),
                            None,
                        )
                        if completed_status is not None:
                            weekly = appointment_model.objects.filter(
                                **{
                                    f"{doctor_field}_id": doctor.id,
                                    f"{date_field}__gte": week_start,
                                    f"{date_field}__lte": today,
                                    status_field: completed_status,
                                }
                            ).count()
                            result["weekly_completed_appointment_count"] = weekly
                            result["statistics_status"]["weekly_completed_appointments"] = "available"
                except (FieldError, AttributeError, TypeError):
                    pass

    average = DoctorReview.objects.filter(
        appointment__doctor=doctor,
    ).aggregate(value=Avg("rating"))["value"]
    if average is not None:
        result["average_rating"] = round(float(average), 2)
        result["statistics_status"]["average_rating"] = "available"

    try:
        from appointments.models import Appointment
        from consultations.models import Consultation
        from laboratory.models import LabOrder
        from prescriptions.models import ClinicalPrescription

        upcoming = Appointment.objects.filter(
            doctor=doctor,
            date__gt=today,
        ).exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]).select_related(
            "patient__user"
        )[:10]
        result["upcoming_appointments"] = [
            {
                "appointment_id": item.pk,
                "date": item.date,
                "start_time": item.start_time,
                "patient_id": item.patient_id,
                "patient_name": (
                    " ".join(part for part in (
                        item.patient.user.first_name,
                        item.patient.user.last_name,
                    ) if part).strip() or item.patient.user.email
                ),
                "status": item.status,
            }
            for item in upcoming
        ]
        result["pending_consultations"] = Appointment.objects.filter(
            doctor=doctor,
            status__in=[Appointment.Status.CHECKED_IN, Appointment.Status.IN_CONSULTATION],
        ).count()
        result["pending_prescriptions"] = ClinicalPrescription.objects.filter(
            prescription__doctor=doctor.user,
            prescription__status="pending",
        ).count()
        result["pending_laboratory_orders"] = LabOrder.objects.filter(
            consultation__appointment__doctor=doctor,
            status__in=[LabOrder.Status.PENDING, LabOrder.Status.IN_PROGRESS],
        ).count()
        result["completed_laboratory_reports"] = LabOrder.objects.filter(
            consultation__appointment__doctor=doctor,
            status=LabOrder.Status.COMPLETED,
            report__isnull=False,
        ).count()
        follow_ups = Consultation.objects.filter(
            appointment__doctor=doctor,
            follow_up_date__gte=today,
        ).select_related("appointment__patient__user").order_by("follow_up_date")[:10]
        result["follow_ups"] = [
            {
                "consultation_id": item.pk,
                "date": item.follow_up_date,
                "patient_id": item.appointment.patient_id,
                "patient_name": (
                    " ".join(part for part in (
                        item.appointment.patient.user.first_name,
                        item.appointment.patient.user.last_name,
                    ) if part).strip() or item.appointment.patient.user.email
                ),
            }
            for item in follow_ups
        ]
    except (AttributeError, FieldError, TypeError):
        pass

    return result
