from decimal import Decimal

from django.db import DatabaseError
from django.db.models import Count, Q, Sum
from django.utils import timezone

from appointments.models import Appointment
from billing.models import Invoice


def _user_display_name(user):
    return f"{user.first_name} {user.last_name}".strip()


def _status_counts(queryset):
    counts = queryset.aggregate(
        total=Count("id"),
        booked=Count(
            "id",
            filter=Q(status=Appointment.Status.BOOKED),
        ),
        checked_in=Count(
            "id",
            filter=Q(status=Appointment.Status.CHECKED_IN),
        ),
        in_consultation=Count(
            "id",
            filter=Q(status=Appointment.Status.IN_CONSULTATION),
        ),
        completed=Count(
            "id",
            filter=Q(status=Appointment.Status.COMPLETED),
        ),
        cancelled=Count(
            "id",
            filter=Q(status=Appointment.Status.CANCELLED),
        ),
        no_show=Count(
            "id",
            filter=Q(status=Appointment.Status.NO_SHOW),
        ),
    )
    return counts


def _appointment_row(appointment):
    return {
        "appointment_id": appointment.pk,
        "patient_id": appointment.patient_id,
        "patient_name": _user_display_name(appointment.patient.user),
        "patient_phone": appointment.patient.user.phone,
        "doctor_id": appointment.doctor_id,
        "doctor_name": _user_display_name(appointment.doctor.user),
        "token_number": appointment.token_number,
        "start_time": appointment.start_time,
        "status": appointment.status,
    }


def get_daily_queue(doctor_id=None, status=None):
    today = timezone.localdate()
    appointments = Appointment.objects.filter(date=today)
    if doctor_id is not None:
        appointments = appointments.filter(doctor_id=doctor_id)
    if status is not None:
        appointments = appointments.filter(status=status)

    rows = list(
        appointments.select_related(
            "patient__user",
            "doctor__user",
        ).order_by("doctor_id", "token_number")
    )
    counts = _status_counts(appointments)
    return {
        "date": today,
        "doctor_id": doctor_id,
        "total_appointments": counts["total"],
        "summary": {
            key: counts[key]
            for key in (
                "booked",
                "checked_in",
                "in_consultation",
                "completed",
                "cancelled",
                "no_show",
            )
        },
        "queue": [_appointment_row(appointment) for appointment in rows],
    }


def _billing_summary():
    try:
        unpaid_qs = Invoice.objects.filter(
            status=Invoice.Status.ISSUED,
        ).select_related("patient__user").only(
            "id",
            "invoice_number",
            "patient_id",
            "patient__user__first_name",
            "patient__user__last_name",
            "appointment_id",
            "amount",
            "status",
            "issued_at",
        )
        aggregates = unpaid_qs.aggregate(
            unpaid_invoice_count=Count("id"),
            outstanding_amount=Sum("amount"),
        )
        outstanding_amount = (
            aggregates["outstanding_amount"] or Decimal("0.00")
        ).quantize(Decimal("0.01"))
        recent_unpaid = list(unpaid_qs.order_by("-issued_at", "-id")[:20])
    except DatabaseError:
        return {
            "available": False,
            "unavailable_reason": "Billing records are unavailable.",
            "unpaid_invoice_count": None,
            "outstanding_amount": None,
            "invoices": [],
        }
    return {
        "available": True,
        "unavailable_reason": None,
        "unpaid_invoice_count": aggregates["unpaid_invoice_count"],
        "outstanding_amount": str(outstanding_amount),
        "invoices": [
            {
                "id": invoice.pk,
                "invoice_number": invoice.invoice_number,
                "patient_id": invoice.patient_id,
                "patient_name": _user_display_name(invoice.patient.user),
                "appointment_id": invoice.appointment_id,
                "amount": str(invoice.amount),
                "status": invoice.status,
                "issued_at": invoice.issued_at,
            }
            for invoice in recent_unpaid
        ],
    }


def get_receptionist_dashboard():
    today = timezone.localdate()
    appointments = Appointment.objects.filter(date=today)
    counts = _status_counts(appointments)
    rows = list(
        appointments.select_related(
            "patient__user",
            "doctor__user",
        ).order_by("doctor_id", "token_number")
    )

    queues = {}
    for appointment in rows:
        doctor_queue = queues.setdefault(
            appointment.doctor_id,
            {
                "doctor_id": appointment.doctor_id,
                "doctor_name": _user_display_name(appointment.doctor.user),
                "appointments": [],
            },
        )
        doctor_queue["appointments"].append(_appointment_row(appointment))

    return {
        "date": today,
        "appointments": counts,
        "billing": _billing_summary(),
        "doctor_queues": list(queues.values()),
    }
