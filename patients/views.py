from rest_framework import status, generics, filters
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated
)

from django_filters.rest_framework import DjangoFilterBackend

from .models import PatientProfile

from .serializers import (
    PatientRegistrationSerializer,
    PatientManagementSerializer,
    PincodeLookupRequestSerializer,
    PincodeLookupResponseSerializer,
)

from .permissions import (
    CanRegisterPatient,
    CanViewPatient,
    CanUpdatePatient
)

from .filters import PatientFilter
from common.pagination import PatientPagination
from drf_spectacular.utils import extend_schema
from .services.pincode_service import (
    InvalidPincode,
    PincodeNotFound,
    PincodeServiceUnavailable,
    lookup_pincode,
)
from common.clinical_dev import (
    ClinicalDevModeMixin,
    get_local_development_receptionist,
)
from accounts.services.audit import log_audit_event


class PatientDevModeMixin(ClinicalDevModeMixin):
    @property
    def clinical_dev_mode(self):
        return (
            settings.DEBUG
            and self._local_development_request
            and (
                settings.PATIENT_API_TEST_MODE
                or settings.RECEPTIONIST_API_TEST_MODE
            )
        )

    @property
    def clinical_dev_requires_user(self):
        return settings.RECEPTIONIST_API_TEST_MODE

    def get_development_user(self, request):
        if settings.RECEPTIONIST_API_TEST_MODE:
            return get_local_development_receptionist(request)
        return super().get_development_user(request)


# Task 1: Public patient self-registration
class PatientRegisterAPIView(APIView):

    permission_classes = [AllowAny]

    authentication_classes = []

    serializer_class = PatientRegistrationSerializer

    def post(self, request):

        serializer = PatientRegistrationSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        patient = serializer.save()
        log_audit_event(
            actor=patient.user,
            action="patient_registered",
            instance=patient,
            request=request,
            description="Patient self-registration completed.",
        )

        return Response(
            {
                "message": "Patient registered successfully.",
                "patient": serializer.data
            },
            status=status.HTTP_201_CREATED
        )


# Task 1 and Task 2: List and register patients
class PatientCreateAPIView(PatientDevModeMixin, generics.ListCreateAPIView):

    # Retrieve patients with related User and Role
    # Shared pagination
    pagination_class = PatientPagination

    # Filtering, searching and ordering
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    filterset_class = PatientFilter

    # Search fields
    search_fields = [
        "user__first_name",
        "user__last_name",
        "user__phone",
        "user__email"
    ]

    # Ordering fields
    ordering_fields = [
        "id",
        "user__first_name",
        "user__date_joined"
    ]

    ordering = ["id"]

    def get_queryset(self):
        queryset = PatientProfile.objects.select_related(
            "user",
            "user__role",
        ).all().order_by("id")
        user = self.request.user
        if self.clinical_dev_mode or user.is_superuser:
            return queryset

        patient = getattr(user, "patient_profile", None)
        if patient is not None:
            return queryset.filter(pk=patient.pk)
        return queryset

    # Select permission according to request method
    def get_permissions(self):

        # Temporary local development testing
        if self.clinical_dev_mode and not settings.RECEPTIONIST_API_TEST_MODE:

            return [AllowAny()]

        # Staff patient registration
        if self.request.method == "POST":

            return [
                IsAuthenticated(),
                CanRegisterPatient()
            ]

        # List patients
        return [
            IsAuthenticated(),
            CanViewPatient()
        ]

    # Select serializer according to request method
    def get_serializer_class(self):

        if self.request.method == "POST":

            return PatientRegistrationSerializer

        return PatientManagementSerializer

    # Register patient
    def create(self, request, *args, **kwargs):

        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        serializer.save()

        return Response(
            {
                "message": "Patient registered successfully.",
                "patient": serializer.data
            },
            status=status.HTTP_201_CREATED
        )


# Task 2: Retrieve and update patient
class PatientDetailAPIView(
    PatientDevModeMixin,
    generics.RetrieveUpdateAPIView
):

    serializer_class = PatientManagementSerializer

    # Disable list filters for individual patient
    filter_backends = []

    def get_queryset(self):
        queryset = PatientProfile.objects.select_related(
            "user",
            "user__role",
        ).all()
        user = self.request.user
        if self.clinical_dev_mode or user.is_superuser:
            return queryset
        patient = getattr(user, "patient_profile", None)
        if patient is not None:
            return queryset.filter(pk=patient.pk)
        return queryset

    # Select permission according to request method
    def get_permissions(self):

        # Temporary local development testing
        if self.clinical_dev_mode and not settings.RECEPTIONIST_API_TEST_MODE:

            return [AllowAny()]

        # Update patient
        if self.request.method in ["PUT", "PATCH"]:

            return [
                IsAuthenticated(),
                CanUpdatePatient()
            ]

        # Retrieve patient
        return [
            IsAuthenticated(),
            CanViewPatient()
        ]

    # Update patient information
    def update(self, request, *args, **kwargs):

        # Identify full or partial update
        partial = kwargs.pop("partial", False)

        # Retrieve patient
        patient = self.get_object()

        # Validate updated details
        serializer = self.get_serializer(
            patient,
            data=request.data,
            partial=partial
        )

        serializer.is_valid(raise_exception=True)

        # Save updated details
        serializer.save()

        return Response(
            {
                "message": "Patient updated successfully.",
                "patient": serializer.data
            },
            status=status.HTTP_200_OK
        )


class PincodeLookupAPIView(PatientDevModeMixin, APIView):

    serializer_class = PincodeLookupRequestSerializer
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        responses={200: PincodeLookupResponseSerializer},
        description=(
            "Look up Indian post office locations by six-digit pincode."
        ),
    )
    def get(self, request, pincode):
        request_serializer = PincodeLookupRequestSerializer(
            data={"pincode": pincode}
        )
        request_serializer.is_valid(raise_exception=True)

        try:
            data = lookup_pincode(request_serializer.validated_data["pincode"])
        except InvalidPincode as exc:
            return Response(
                {"error": str(exc), "details": {}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PincodeNotFound as exc:
            return Response(
                {"error": str(exc), "details": {}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PincodeServiceUnavailable as exc:
            return Response(
                {"error": str(exc), "details": {}},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "message": "Location retrieved successfully.",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )