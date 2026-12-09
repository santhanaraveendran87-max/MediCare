from dataclasses import dataclass
from datetime import datetime, timedelta

from django.utils import timezone

from accounts.permissions import is_approved_active_user
from appointments.models import Appointment
from doctors.models import Doctor, DoctorSchedule


_NON_BLOCKING_STATUSES = (
    Appointment.Status.CANCELLED,
    Appointment.Status.NO_SHOW,
)


@dataclass(frozen=True)
class SlotAvailability:
    schedule: DoctorSchedule | None
    total_slots: int
    scheduled_slots: tuple[tuple[object, object], ...]
    available_slots: tuple[tuple[object, object], ...]


def get_slot_availability(
    doctor: Doctor,
    date,
    *,
    slot_duration_minutes=None,
    exclude_appointment_id=None,
    now=None,
):
    schedule = doctor.schedules.filter(
        day_of_week=date.weekday(),
        is_active=True,
    ).first()
    if schedule is None:
        return SlotAvailability(None, 0, (), ())

    start = datetime.combine(date, schedule.start_time)
    end = datetime.combine(date, schedule.end_time)
    duration = timedelta(
        minutes=slot_duration_minutes or schedule.slot_duration
    )
    if duration <= timedelta(0):
        return SlotAvailability(None, 0, (), ())
    scheduled_slots = []
    while start + duration <= end:
        slot_end = start + duration
        scheduled_slots.append((start.time(), slot_end.time()))
        start = slot_end

    if (
        not doctor.is_available
        or doctor.department_id is None
        or not doctor.department.is_active
        or not is_approved_active_user(doctor.user)
        or not doctor.user.role
        or not doctor.user.role.is_active
        or doctor.leaves.filter(leave_date=date).exists()
    ):
        return SlotAvailability(
            schedule,
            len(scheduled_slots),
            tuple(scheduled_slots),
            (),
        )

    current_time = timezone.localtime(now or timezone.now())
    local_today = timezone.localdate(now or timezone.now())
    if date < local_today:
        return SlotAvailability(
            schedule,
            len(scheduled_slots),
            tuple(scheduled_slots),
            (),
        )

    occupied_slots = Appointment.objects.filter(
        doctor=doctor,
        date=date,
    ).exclude(status__in=_NON_BLOCKING_STATUSES)
    if exclude_appointment_id is not None:
        occupied_slots = occupied_slots.exclude(pk=exclude_appointment_id)
    occupied = tuple(occupied_slots.values_list("start_time", "end_time"))

    available = []
    for slot_start, slot_end in scheduled_slots:
        if date == local_today and slot_start <= current_time.time().replace(
            tzinfo=None
        ):
            continue
        if any(
            booked_start < slot_end and booked_end > slot_start
            for booked_start, booked_end in occupied
        ):
            continue
        available.append((slot_start, slot_end))

    return SlotAvailability(
        schedule,
        len(scheduled_slots),
        tuple(scheduled_slots),
        tuple(available),
    )
