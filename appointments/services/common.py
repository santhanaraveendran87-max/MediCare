from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError


class AppointmentConflict(APIException):

    status_code = 409
    default_detail = "The requested appointment slot is no longer available."
    default_code = "appointment_conflict"


def validate_appointment_date(date):
    today = timezone.localdate()
    if date < today:
        raise ValidationError({"date": "Appointment date cannot be in the past."})
    if date > today + timedelta(days=30):
        raise ValidationError({
            "date": "Appointments can only be booked up to 30 days ahead."
        })


def local_datetime(date, time):
    return timezone.make_aware(
        datetime.combine(date, time),
        timezone.get_current_timezone(),
    )


def cancellation_deadline(appointment):
    scheduled_at = local_datetime(appointment.date, appointment.start_time)
    return scheduled_at - timezone.localtime() >= timedelta(hours=2)


def no_show_is_due(appointment, now=None):
    grace_minutes = settings.APPOINTMENT_NO_SHOW_GRACE_MINUTES
    if grace_minutes < 0:
        raise ValueError("APPOINTMENT_NO_SHOW_GRACE_MINUTES cannot be negative.")
    scheduled_at = local_datetime(appointment.date, appointment.start_time)
    current_time = timezone.localtime(now or timezone.now())
    return scheduled_at + timedelta(minutes=grace_minutes) <= current_time
