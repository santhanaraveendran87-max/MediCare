from datetime import datetime, timedelta

from django.utils import timezone
from django.apps import apps
from django.db.models import Avg
from django.core.exceptions import FieldError

from .models import DoctorLeave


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
    if not doctor.user.is_active:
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
    schedule = get_doctor_schedule_for_date(doctor, date)
    if (
        schedule is None
        or not doctor.is_available
        or not doctor.user.is_active
        or is_doctor_on_leave(doctor, date)
    ):
        return []

    duration = timedelta(minutes=duration_minutes or schedule.slot_duration)
    base_date = timezone.now().date()
    if date < base_date:
        return []

    start = datetime.combine(date, schedule.start_time)
    end = datetime.combine(date, schedule.end_time)
    slots = []
    while start + duration <= end:
        slots.append(start.time().replace(second=0, microsecond=0))
        start += duration
    return slots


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
                        completed = todays.filter(
                            **{status_field: "completed"}
                        ).count()
                        weekly = appointment_model.objects.filter(
                            **{
                                f"{doctor_field}_id": doctor.id,
                                f"{date_field}__gte": week_start,
                                f"{date_field}__lte": today,
                                status_field: "completed",
                            }
                        ).count()
                        result["weekly_completed_appointment_count"] = weekly
                        result["statistics_status"]["weekly_completed_appointments"] = "available"
                except (FieldError, AttributeError, TypeError):
                    pass

    try:
        review_model = apps.get_model("reviews", "Review")
    except LookupError:
        review_model = None

    if review_model is not None:
        names = _model_field_names(review_model)
        doctor_field = _first_field(review_model, ("doctor", "doctor_profile"))
        rating_field = _first_field(review_model, ("rating", "score"))
        if doctor_field and rating_field:
            try:
                average = review_model.objects.filter(
                    **{f"{doctor_field}_id": doctor.id}
                ).aggregate(value=Avg(rating_field))["value"]
                if average is not None:
                    result["average_rating"] = round(float(average), 2)
                    result["statistics_status"]["average_rating"] = "available"
            except (FieldError, AttributeError, TypeError):
                pass

    return result
