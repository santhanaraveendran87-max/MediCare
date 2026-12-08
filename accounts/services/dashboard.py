from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from appointments.models import Appointment
from billing.models import Invoice
from departments.models import Department
from doctors.models import Doctor
from patients.models import PatientProfile


def get_admin_dashboard(month=None):
    month = month or timezone.localdate().replace(day=1)
    year = month.year
    month_number = month.month

    appointments = Appointment.objects.filter(
        date__year=year,
        date__month=month_number,
    )
    appointment_stats = appointments.aggregate(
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

    revenue = Invoice.objects.filter(
        status=Invoice.Status.PAID,
        paid_at__year=year,
        paid_at__month=month_number,
    ).aggregate(total=Sum("amount"), count=Count("id"))

    department_stats = Department.objects.filter(is_active=True).annotate(
        doctor_count=Count(
            "doctors",
            filter=Q(doctors__user__is_active=True),
            distinct=True,
        ),
        appointment_count=Count(
            "doctors__appointments",
            filter=Q(
                doctors__appointments__date__year=year,
                doctors__appointments__date__month=month_number,
            ),
            distinct=True,
        ),
    ).order_by("name")

    top_doctors = Doctor.objects.filter(
        user__is_active=True,
        user__registration_status="approved",
        user__role__is_active=True,
    ).select_related(
        "user",
        "department",
    ).annotate(
        completed_appointments=Count(
            "appointments",
            filter=Q(
                appointments__status=Appointment.Status.COMPLETED,
                appointments__date__year=year,
                appointments__date__month=month_number,
            ),
            distinct=True,
        ),
        average_rating=Avg(
            "appointments__review__rating",
            filter=Q(
                appointments__status=Appointment.Status.COMPLETED,
                appointments__date__year=year,
                appointments__date__month=month_number,
            ),
            distinct=True,
        ),
    ).order_by(
        "-completed_appointments",
        "-average_rating",
        "id",
    )[:5]

    return {
        "month": f"{year:04d}-{month_number:02d}",
        "patients": {
            "total": PatientProfile.objects.count(),
        },
        "appointments": appointment_stats,
        "monthly_revenue": {
            "paid_invoice_count": revenue["count"],
            "amount": str(revenue["total"] or "0.00"),
        },
        "department_statistics": [
            {
                "id": department.pk,
                "name": department.name,
                "doctor_count": department.doctor_count,
                "appointment_count": department.appointment_count,
            }
            for department in department_stats
        ],
        "top_doctors": [
            {
                "id": doctor.pk,
                "name": (
                    f"{doctor.user.first_name} {doctor.user.last_name}".strip()
                ),
                "department": (
                    doctor.department.name if doctor.department else None
                ),
                "completed_appointments": doctor.completed_appointments,
                "average_rating": (
                    float(doctor.average_rating)
                    if doctor.average_rating is not None
                    else None
                ),
            }
            for doctor in top_doctors
        ],
    }
