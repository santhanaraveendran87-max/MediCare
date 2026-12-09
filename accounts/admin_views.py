import django_filters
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
    AdminUserListSerializer,
    AuditLogSerializer,
    AdminUserRoleSerializer,
    AdminUserStatusSerializer,
    PermissionSerializer,
    RoleSerializer,
    RolePermissionsSerializer,
    StaffSerializer,
    StaffRegistrationReviewSerializer,
)
from accounts.models import AuditLog, Permission, Role, User
from accounts.permissions import IsAdminStaff
from accounts.services.audit import log_audit_event
from .services.dashboard import get_admin_dashboard


class AuditLogFilter(django_filters.FilterSet):
    created_from = django_filters.DateFilter(
        field_name="created_at__date",
        lookup_expr="gte",
    )
    created_to = django_filters.DateFilter(
        field_name="created_at__date",
        lookup_expr="lte",
    )

    class Meta:
        model = AuditLog
        fields = ("action", "model_name", "user")


def _audit_value(value):
    if hasattr(value, "pk"):
        return value.pk
    if isinstance(value, (list, tuple, set)):
        return [_audit_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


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
            changes={
                "name": role.name,
                "description": role.description,
                "is_active": role.is_active,
            },
        )


class AdminRoleDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = RoleSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = Role.objects.prefetch_related("permissions")

    def perform_update(self, serializer):
        role = serializer.instance
        previous_values = {
            "name": role.name,
            "description": role.description,
            "is_active": role.is_active,
        }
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
        changes = {
            "permissions_added": [f"{module}.{action}" for module, action in added],
            "permissions_removed": [f"{module}.{action}" for module, action in removed],
            "updated_fields": sorted(serializer.validated_data.keys()),
        }
        for field in ("name", "description", "is_active"):
            if field in serializer.validated_data:
                changes[field] = {
                    "from": previous_values[field],
                    "to": getattr(updated_role, field),
                }
        log_audit_event(
            actor=self.request.user,
            action="role_updated",
            instance=updated_role,
            request=self.request,
            description="; ".join(details),
            changes=changes,
        )

    def perform_destroy(self, instance):
        if instance.is_system:
            raise PermissionDenied("System roles cannot be deleted.")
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
            changes={"is_active": {"from": True, "to": False}},
        )


class AdminRolePermissionsView(APIView):
    permission_classes = [IsAuthenticated, IsAdminStaff]

    @extend_schema(request=RolePermissionsSerializer, responses=RoleSerializer)
    def post(self, request, pk):
        role = get_object_or_404(Role.objects.prefetch_related("permissions"), pk=pk)
        serializer = RolePermissionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        previous = set(role.permissions.values_list("module", "action"))
        role.permissions.set(serializer.validated_data["permissions"])
        current = set(role.permissions.values_list("module", "action"))
        added = sorted(current - previous)
        removed = sorted(previous - current)
        log_audit_event(
            actor=request.user,
            action="role_permissions_updated",
            instance=role,
            request=request,
            changes={
                "permissions_added": [f"{module}.{action}" for module, action in added],
                "permissions_removed": [f"{module}.{action}" for module, action in removed],
            },
        )
        return Response(RoleSerializer(role).data)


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
            changes={
                "module": permission.module,
                "action": permission.action,
                "description": permission.description,
            },
        )


class AdminPermissionDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PermissionSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = Permission.objects.all()

    def perform_update(self, serializer):
        previous = {
            field: getattr(serializer.instance, field)
            for field in serializer.validated_data
        }
        permission = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action="permission_updated",
            instance=permission,
            request=self.request,
            changes={
                field: {
                    "from": _audit_value(previous[field]),
                    "to": _audit_value(value),
                }
                for field, value in serializer.validated_data.items()
            },
        )

    def perform_destroy(self, instance):
        log_audit_event(
            actor=self.request.user,
            action="permission_deleted",
            instance=instance,
            request=self.request,
            changes={
                "module": instance.module,
                "action": instance.action,
                "description": instance.description,
            },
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
            changes={
                "email": user.email,
                "role": user.role_id,
                "is_active": user.is_active,
            },
        )


class AdminUserListView(generics.ListAPIView):
    serializer_class = AdminUserListSerializer
    permission_classes = [IsAuthenticated, IsAdminStaff]
    queryset = User.objects.exclude(is_superuser=True).select_related("role").order_by("id")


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
        previous = {
            field: getattr(serializer.instance, field)
            for field in serializer.validated_data
            if field != "password"
        }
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
            changes={
                field: {
                    "from": _audit_value(previous[field]),
                    "to": _audit_value(value),
                }
                for field, value in serializer.validated_data.items()
                if field != "password"
            },
        )

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        log_audit_event(
            actor=self.request.user,
            action="staff_deactivated",
            instance=instance,
            request=self.request,
            changes={"is_active": {"from": True, "to": False}},
        )


class AdminUserRoleUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminStaff]

    @extend_schema(request=AdminUserRoleSerializer, responses=StaffSerializer)
    def patch(self, request, pk):
        user = get_object_or_404(
            User.objects
            .exclude(is_superuser=True)
            .select_related("role"),
            pk=pk,
        )
        serializer = AdminUserRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        if user.pk == request.user.pk and role.pk != user.role_id:
            raise PermissionDenied("You cannot change your own role.")
        previous_role_id = user.role_id
        user.role = role
        user.save(update_fields=["role"])
        log_audit_event(
            actor=request.user,
            action="staff_role_updated",
            instance=user,
            request=request,
            changes={"role": {"from": previous_role_id, "to": role.pk}},
        )
        return Response(StaffSerializer(user).data)


class AdminUserStatusUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminStaff]

    @extend_schema(request=AdminUserStatusSerializer, responses=StaffSerializer)
    def patch(self, request, pk):
        user = get_object_or_404(
            User.objects
            .exclude(is_superuser=True)
            .select_related("role"),
            pk=pk,
        )
        serializer = AdminUserStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        is_active = serializer.validated_data["is_active"]
        if user.pk == request.user.pk and not is_active:
            raise PermissionDenied("You cannot deactivate your own account.")
        previous_status = user.is_active
        user.is_active = is_active
        user.save(update_fields=["is_active"])
        log_audit_event(
            actor=request.user,
            action="staff_status_updated",
            instance=user,
            request=request,
            changes={"is_active": {"from": previous_status, "to": is_active}},
        )
        return Response(StaffSerializer(user).data)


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
                registration.is_staff = False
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
                registration.is_staff = False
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
                changes={
                    "registration_status": registration.registration_status,
                    "is_active": registration.is_active,
                },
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
    filterset_class = AuditLogFilter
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
