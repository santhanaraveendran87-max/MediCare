from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework_simplejwt.views import (
    TokenRefreshView,
)
from accounts.auth_views import LoginView, ProfileView
from accounts.admin_views import AdminDashboardView


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/profile/", ProfileView.as_view(), name="profile"),
    path(
        "api/dashboard/admin/",
        AdminDashboardView.as_view(),
        name="dashboard-admin",
    ),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
    path("api/auth/", include("accounts.auth_urls")),
    path("api/admin/", include("accounts.admin_urls")),
    path("api/departments/", include("departments.urls")),
    path("api/", include("accounts.receptionist_urls")),
    path("api/accounts/", include("accounts.urls")),
    path("api/", include("patients.urls")),
    path("api/", include("appointments.urls")),
    path("api/", include("consultations.urls")),
    path("api/", include("reviews.urls")),
    path("api/", include("doctors.urls")),
    path("api/", include("laboratory.urls")),
    path("api/", include("prescriptions.urls")),
    path("api/", include("pharmacy.urls")),
    path("api/", include("billing.urls")),
    path("api/", include("notifications.urls")),
    path("api/token/", LoginView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
]
