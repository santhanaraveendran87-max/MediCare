from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import generics
from rest_framework.permissions import BasePermission

from common.clinical_dev import is_local_development_request

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from rest_framework.permissions import AllowAny, IsAuthenticated

from .models import User
from .permissions import IsAdminStaff, IsPharmacist, IsPharmacistOrAdmin
from .serializers import (
    PharmacistProfileSerializer,
    PharmacistRegistrationSerializer,
    PharmacistSerializer,
    ReceptionistAccountSerializer,
)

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

class PharmacistRegistrationView(generics.CreateAPIView):
    serializer_class = PharmacistRegistrationSerializer
    authentication_classes = []
    permission_classes = [AllowAny]


class PharmacistListCreateView(generics.ListCreateAPIView):
    serializer_class = PharmacistSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["is_active"]
    search_fields = ["email", "first_name", "last_name", "phone"]
    ordering_fields = ["id", "first_name", "last_name", "date_joined"]
    ordering = ["id"]

    def get_queryset(self):
        return User.objects.select_related("role").filter(role__name__iexact="Pharmacist")


class PharmacistDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PharmacistSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def get_queryset(self):
        return User.objects.select_related("role").filter(role__name__iexact="Pharmacist")


class PharmacistMeView(generics.RetrieveUpdateAPIView):
    serializer_class = PharmacistProfileSerializer
    permission_classes = [IsAuthenticated, IsPharmacist]

    def get_object(self):
        return self.request.user
