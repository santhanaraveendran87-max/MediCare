from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import filters, generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from accounts.admin_serializers import (
    AdminDashboardResponseSerializer,
    AdminDashboardQuerySerializer,
    AuditLogSerializer,
    PermissionSerializer,
    RoleSerializer,
    StaffSerializer,
    StaffRegistrationReviewSerializer,
)
from accounts.models import AuditLog, Permission, Role, User
from accounts.permissions import IsAdminStaff
from accounts.services.audit import log_audit_event
from .services.dashboard import get_admin_dashboard


class AdminRoleListCreateView(generics.ListCreateAPIView):
    serializer_class = RoleSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = Role.objects.prefetch_related("permissions").order_by("name")

    def perform_create(self, serializer):
        role = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action="role_created",
            instance=role,
            request=self.request,
        )


class AdminRoleDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = RoleSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = Role.objects.prefetch_related("permissions")

    def perform_update(self, serializer):
        role = serializer.instance
        previous = set(
            role.permissions.values_list("module", "action")
        )
        updated_role = serializer.save()
        current = set(
            updated_role.permissions.values_list("module", "action")
        )
        added = sorted(current - previous)
        removed = sorted(previous - current)
        details = []
        if added:
            details.append(f"Added permissions: {added}")
        if removed:
            details.append(f"Removed permissions: {removed}")
        log_audit_event(
            actor=self.request.user,
            action="role_updated",
            instance=updated_role,
            request=self.request,
            description="; ".join(details),
        )

    def perform_destroy(self, instance):
        if (
            self.request.user.role_id == instance.pk
            and not self.request.user.is_superuser
        ):
            raise PermissionDenied("You cannot deactivate your own role.")
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        log_audit_event(
            actor=self.request.user,
            action="role_deactivated",
            instance=instance,
            request=self.request,
        )


class AdminPermissionListCreateView(generics.ListCreateAPIView):
    serializer_class = PermissionSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = Permission.objects.order_by("module", "action")

    def perform_create(self, serializer):
        permission = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action="permission_created",
            instance=permission,
            request=self.request,
        )


class AdminPermissionDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PermissionSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = Permission.objects.all()

    def perform_update(self, serializer):
        permission = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action="permission_updated",
            instance=permission,
            request=self.request,
        )

    def perform_destroy(self, instance):
        log_audit_event(
            actor=self.request.user,
            action="permission_deleted",
            instance=instance,
            request=self.request,
        )
        instance.delete()


class AdminStaffListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]

    def get_queryset(self):
        return (
            User.objects.filter(role__isnull=False)
            .exclude(role__name__iexact="Patient")
            .exclude(is_superuser=True)
            .select_related("role")
            .order_by("id")
        )

    def perform_create(self, serializer):
        user = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action="staff_created",
            instance=user,
            request=self.request,
        )


class AdminStaffDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]

    def get_queryset(self):
        return (
            User.objects.filter(role__isnull=False)
            .exclude(role__name__iexact="Patient")
            .exclude(is_superuser=True)
            .select_related("role")
        )

    def perform_update(self, serializer):
        user = serializer.save()
        fields = sorted(
            field
            for field in serializer.validated_data
            if field != "password"
        )
        log_audit_event(
            actor=self.request.user,
            action="staff_updated",
            instance=user,
            request=self.request,
            description=f"Updated staff fields: {', '.join(fields)}",
        )

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        log_audit_event(
            actor=self.request.user,
            action="staff_deactivated",
            instance=instance,
            request=self.request,
        )


class AdminPendingStaffRegistrationListView(generics.ListAPIView):
    serializer_class = StaffRegistrationReviewSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = User.objects.filter(
        registration_status=User.RegistrationStatus.PENDING,
    ).exclude(
        role__name__iexact="Patient",
    ).exclude(
        role__name__iexact="Admin",
    ).select_related(
        "role",
        "doctor_profile__department",
    ).order_by(
        "date_joined",
    )


class AdminStaffRegistrationActionView(APIView):
    permission_classes = [IsAuthenticated, IsAdminStaff]
    decision = None

    @extend_schema(
        request=None,
        responses=StaffRegistrationReviewSerializer,
    )
    def post(self, request, pk):
        with transaction.atomic():
            registration = get_object_or_404(
                User.objects.select_for_update(),
                pk=pk,
                registration_status=User.RegistrationStatus.PENDING,
            )
            if (
                registration.role is None
                or registration.role.name.casefold() in {"admin", "patient"}
            ):
                raise PermissionDenied(
                    "This account cannot be approved as a staff registration."
                )
            if self.decision == "approve":
                if not registration.role.is_active:
                    raise PermissionDenied(
                        "The registration's role is currently inactive."
                    )
                if (
                    registration.role.name.casefold() == "doctor"
                    and not hasattr(registration, "doctor_profile")
                ):
                    raise PermissionDenied(
                        "A doctor profile is required before approval."
                    )
                registration.registration_status = (
                    User.RegistrationStatus.APPROVED
                )
                registration.is_active = True
                registration.is_staff = True
                if registration.role.name.casefold() == "doctor":
                    registration.doctor_profile.is_available = True
                    registration.doctor_profile.save(
                        update_fields=["is_available"],
                    )
                action = "staff_registration_approved"
            elif self.decision == "reject":
                registration.registration_status = (
                    User.RegistrationStatus.REJECTED
                )
                registration.is_active = False
                action = "staff_registration_rejected"
            else:
                raise PermissionDenied("Unsupported registration decision.")

            registration.save(
                update_fields=[
                    "registration_status",
                    "is_active",
                    "is_staff",
                ],
            )
            decision_description = {
                "approve": "approved",
                "reject": "rejected",
            }[self.decision]
            log_audit_event(
                actor=request.user,
                action=action,
                instance=registration,
                request=request,
                description=(
                    f"{registration.role.name} self-registration was "
                    f"{decision_description}."
                ),
            )
        return Response(StaffRegistrationReviewSerializer(registration).data)


class AdminAuditLogListView(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = AuditLog.objects.select_related("user").all()
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_fields = ("action", "model_name", "user")
    search_fields = ("action", "model_name", "object_id", "description")
    ordering_fields = ("created_at", "action", "model_name")
    ordering = ("-created_at",)


class AdminDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsAdminStaff]

    @extend_schema(
        parameters=[AdminDashboardQuerySerializer],
        responses=AdminDashboardResponseSerializer,
    )
    def get(self, request):
        query_serializer = AdminDashboardQuerySerializer(
            data=request.query_params,
        )
        query_serializer.is_valid(raise_exception=True)
        month = query_serializer.validated_data.get("month")
        return Response(get_admin_dashboard(month=month))
