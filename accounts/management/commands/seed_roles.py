from django.core.management.base import BaseCommand
from accounts.models import Permission, Role
from accounts.role_permissions import DEFAULT_ROLE_PERMISSIONS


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
            if not role.is_system:
                role.is_system = True
                role.save(update_fields=["is_system"])

            for module, action in DEFAULT_ROLE_PERMISSIONS.get(
                role_name,
                (),
            ):
                permission, _ = Permission.objects.get_or_create(
                    module=module,
                    action=action,
                    defaults={
                        "description": (
                            f"Default {role_name.lower()} {module} "
                            f"{action} access."
                        ),
                    },
                )
                role.permissions.add(permission)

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
