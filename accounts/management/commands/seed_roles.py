from django.core.management.base import BaseCommand
from accounts.models import Role


class Command(BaseCommand):

    help = "Create default MediCare roles"

    def handle(self, *args, **kwargs):

        roles = {
            "Admin": "Manage users, roles and permissions",
            "Doctor": "Manage consultations and prescriptions",
            "Receptionist": "Manage patients and appointments",
            "Lab Technician": "Manage lab orders and reports",
            "Pharmacist": "Manage medicines and dispensing",
            "Patient": "Book appointments and view medical records",
        }

        for name, description in roles.items():

            role, created = Role.objects.get_or_create(
                name=name,
                defaults={"description": description}
            )

            if created:
                self.stdout.write(
                    self.style.SUCCESS(f"Created {name}")
                )
            else:
                self.stdout.write(f"{name} already exists")