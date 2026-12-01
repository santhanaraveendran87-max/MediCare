from django.core.management.base import BaseCommand
from accounts.models import Role


class Command(BaseCommand):

    help = "Create default MediCare roles"

    def handle(self, *args, **kwargs):

        roles = [
            "Admin",
            "Doctor",
            "Receptionist",
            "Lab Technician",
            "Pharmacist",
            "Patient",
        ]

        for role_name in roles:

            role, created = Role.objects.get_or_create(
                name=role_name
            )

            if created:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Created role: {role_name}"
                    )
                )
            else:
                self.stdout.write(
                    f"Role already exists: {role_name}"
                )