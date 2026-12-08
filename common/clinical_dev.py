from ipaddress import ip_address
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import DisallowedHost
from django.db import transaction
from rest_framework.exceptions import PermissionDenied


def is_local_development_request(request):
    if hasattr(request, "_request"):
        request = request._request
    if (
        not settings.DEBUG
        or not settings.LOCAL_API_TEST_MODE_ENABLED
    ):
        return False

    try:
        hostname = urlsplit(f"//{request.get_host()}").hostname
        remote_address = ip_address(request.META.get("REMOTE_ADDR", ""))
    except (DisallowedHost, TypeError, ValueError):
        return False

    if not hostname:
        return False

    if hostname == "testserver":
        host_is_local = True
    elif hostname == "localhost":
        host_is_local = True
    else:
        try:
            host_is_local = ip_address(hostname).is_loopback
        except ValueError:
            host_is_local = False

    return host_is_local and remote_address.is_loopback


@transaction.atomic
def get_local_development_receptionist(request):
    if not is_local_development_request(request):
        raise PermissionDenied(
            "The local receptionist is available only from the isolated "
            "local test environment."
        )

    from accounts.models import Role

    role = Role.objects.filter(
        name__iexact="Receptionist",
        is_active=True,
    ).first()
    if role is None:
        raise PermissionDenied(
            "An active Receptionist role is required. Run seed_roles first."
        )

    User = get_user_model()
    receptionist, created = User.objects.get_or_create(
        email=settings.RECEPTIONIST_DEV_EMAIL,
        defaults={
            "first_name": "Local Development",
            "last_name": "Receptionist",
            "role": role,
            "is_active": True,
            "is_staff": False,
            "is_superuser": False,
        },
    )
    if created:
        receptionist.set_unusable_password()
        receptionist.save(update_fields=["password"])
    elif (
        not receptionist.is_active
        or receptionist.is_staff
        or receptionist.is_superuser
        or receptionist.role_id != role.pk
        or receptionist.has_usable_password()
    ):
        raise PermissionDenied(
            "The reserved local receptionist account is not configured safely."
        )
    return receptionist


@transaction.atomic
def get_local_development_admin(request):
    if not is_local_development_request(request):
        raise PermissionDenied(
            "The local development administrator is available only "
            "from the isolated local test environment."
        )

    User = get_user_model()
    admin, created = User.objects.get_or_create(
        email=settings.CLINICAL_DEV_ADMIN_EMAIL,
        defaults={
            "first_name": "Local Development",
            "last_name": "Administrator",
            "is_active": True,
            "is_staff": True,
            "is_superuser": True,
        },
    )
    if created:
        admin.set_unusable_password()
        admin.save(update_fields=["password"])
    elif (
        not admin.is_active
        or not admin.is_staff
        or not admin.is_superuser
        or admin.has_usable_password()
    ):
        raise PermissionDenied(
            "The reserved local development administrator account "
            "is not configured safely."
        )
    return admin


class ClinicalDevModeMixin:
    """Opt in from doctors, consultations, prescriptions, or laboratory API views.

    For views that depend on request.user, set clinical_dev_requires_user
    to True to associate the request with a local development account.
    Keep ownership checks in the view's normal queryset and save logic.
    """

    clinical_dev_requires_user = False

    def initialize_request(self, request, *args, **kwargs):
        self._local_development_request = is_local_development_request(request)
        return super().initialize_request(request, *args, **kwargs)

    @property
    def clinical_dev_mode(self):
        return (
            settings.DEBUG
            and settings.CLINICAL_DEV_MODE
            and self._local_development_request
        )

    def get_authenticators(self):
        if self.clinical_dev_mode:
            return []
        return super().get_authenticators()

    def perform_authentication(self, request):
        if self.clinical_dev_mode:
            request.user = self.get_development_user(request)
            return
        super().perform_authentication(request)

    def get_development_user(self, request):
        return get_local_development_admin(request)

    def check_permissions(self, request):
        if self.clinical_dev_mode and not self.clinical_dev_requires_user:
            return
        super().check_permissions(request)
