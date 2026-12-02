from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.exceptions import PermissionDenied


class ClinicalDevModeMixin:
    """Opt in from doctors, consultations, prescriptions, or laboratory API views.

    For views that depend on request.user, set clinical_dev_requires_user
    to True to retain permissions and use the configured local account.
    Keep ownership checks in the view's normal queryset and save logic.
    """

    clinical_dev_requires_user = False

    @property
    def clinical_dev_mode(self):
        return settings.DEBUG and settings.CLINICAL_DEV_MODE

    def get_authenticators(self):
        if self.clinical_dev_mode:
            return []
        return super().get_authenticators()

    def perform_authentication(self, request):
        if self.clinical_dev_mode and self.clinical_dev_requires_user:
            user_id = settings.CLINICAL_DEV_USER_ID
            user = None
            if user_id:
                user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
            if user is None:
                raise PermissionDenied(
                    "Set CLINICAL_DEV_USER_ID to an existing active local user."
                )
            request.user = user
            return
        super().perform_authentication(request)

    def check_permissions(self, request):
        if self.clinical_dev_mode and not self.clinical_dev_requires_user:
            return
        super().check_permissions(request)
