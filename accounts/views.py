from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import generics
from rest_framework.permissions import BasePermission

from common.clinical_dev import is_local_development_request

from .permissions import IsAdminStaff
from .serializers import ReceptionistAccountSerializer


class CanManageReceptionistAccounts(BasePermission):
    message = "Only admin staff can manage receptionist accounts."

    def has_permission(self, request, view):
        if (
            settings.RECEPTIONIST_API_TEST_MODE
            and is_local_development_request(request)
        ):
            return True
        return IsAdminStaff().has_permission(request, view)


class ReceptionistAccountListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = ReceptionistAccountSerializer
    permission_classes = [CanManageReceptionistAccounts]

    def get_queryset(self):
        User = get_user_model()
        return (
            User.objects.filter(role__name__iexact="Receptionist")
            .exclude(email__iexact=settings.RECEPTIONIST_DEV_EMAIL)
            .select_related("role")
            .order_by("id")
        )


class ReceptionistAccountDetailAPIView(
    generics.RetrieveUpdateDestroyAPIView,
):
    serializer_class = ReceptionistAccountSerializer
    permission_classes = [CanManageReceptionistAccounts]

    def get_queryset(self):
        User = get_user_model()
        return (
            User.objects.filter(role__name__iexact="Receptionist")
            .exclude(email__iexact=settings.RECEPTIONIST_DEV_EMAIL)
            .select_related("role")
        )

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
