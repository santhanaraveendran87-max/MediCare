from django.contrib import admin
from django.urls import path, include

from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView
)


urlpatterns = [

    # Django admin
    path("admin/", admin.site.urls),

    # Temporary JWT authentication routes
    path(
        "api/token/",
        TokenObtainPairView.as_view(),
        name="token_obtain_pair"
    ),

    path(
        "api/token/refresh/",
        TokenRefreshView.as_view(),
        name="token_refresh"
    ),

    # Prescriptions API
    path("api/", include("prescriptions.urls")),

    # Laboratory API
    path("api/", include("laboratory.urls")),

]