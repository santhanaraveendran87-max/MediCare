from django.urls import path

from .admin_views import (
    AdminAuditLogListView,
    AdminDashboardView,
    AdminPermissionDetailView,
    AdminPermissionListCreateView,
    AdminRoleDetailView,
    AdminRoleListCreateView,
    AdminRolePermissionsView,
    AdminPendingStaffRegistrationListView,
    AdminStaffRegistrationActionView,
    AdminStaffDetailView,
    AdminStaffListCreateView,
    AdminUserListView,
    AdminUserRoleUpdateView,
    AdminUserStatusUpdateView,
)


urlpatterns = [
    path("dashboard/", AdminDashboardView.as_view(), name="admin-dashboard"),
    path("roles/", AdminRoleListCreateView.as_view(), name="admin-role-list"),
    path(
        "roles/<int:pk>/",
        AdminRoleDetailView.as_view(),
        name="admin-role-detail",
    ),
    path(
        "roles/<int:pk>/permissions/",
        AdminRolePermissionsView.as_view(),
        name="admin-role-permissions",
    ),
    path(
        "permissions/",
        AdminPermissionListCreateView.as_view(),
        name="admin-permission-list",
    ),
    path(
        "permissions/<int:pk>/",
        AdminPermissionDetailView.as_view(),
        name="admin-permission-detail",
    ),
    path("staff/", AdminStaffListCreateView.as_view(), name="admin-staff-list"),
    path(
        "staff/<int:pk>/",
        AdminStaffDetailView.as_view(),
        name="admin-staff-detail",
    ),
    path("users/", AdminUserListView.as_view(), name="admin-user-list"),
    path(
        "users/<int:pk>/role/",
        AdminUserRoleUpdateView.as_view(),
        name="admin-user-role-update",
    ),
    path(
        "users/<int:pk>/status/",
        AdminUserStatusUpdateView.as_view(),
        name="admin-user-status-update",
    ),
    path(
        "staff-registrations/",
        AdminPendingStaffRegistrationListView.as_view(),
        name="admin-pending-staff-registrations",
    ),
    path(
        "staff-registrations/<int:pk>/approve/",
        AdminStaffRegistrationActionView.as_view(decision="approve"),
        name="admin-staff-registration-approve",
    ),
    path(
        "staff-registrations/<int:pk>/reject/",
        AdminStaffRegistrationActionView.as_view(decision="reject"),
        name="admin-staff-registration-reject",
    ),
    path("audit-logs/", AdminAuditLogListView.as_view(), name="admin-audit-log-list"),
]
