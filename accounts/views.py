from rest_framework import filters, generics
from rest_framework.permissions import AllowAny, IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend

from .models import User
from .permissions import IsPharmacist, IsPharmacistOrAdmin
from .serializers import (
    PharmacistProfileSerializer,
    PharmacistRegistrationSerializer,
    PharmacistSerializer,
)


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
