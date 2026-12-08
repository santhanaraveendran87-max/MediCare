from django.core.management.base import BaseCommand
from django.utils import timezone

from appointments.models import Appointment
from appointments.services.status import mark_no_show_if_due


class Command(BaseCommand):

    help = "Mark overdue booked appointments as no-show."

    def handle(self, *args, **options):
        appointment_ids = Appointment.objects.filter(
            status=Appointment.Status.BOOKED,
            date__lte=timezone.localdate(),
        ).values_list("pk", flat=True)

        updated = sum(
            mark_no_show_if_due(appointment_id)
            for appointment_id in appointment_ids.iterator()
        )
        self.stdout.write(
            self.style.SUCCESS(f"Marked {updated} appointment(s) as no-show.")
        )
