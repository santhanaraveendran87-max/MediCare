from django.urls import path

from .views import (
    PharmacistDetailView,
    PharmacistListCreateView,
    PharmacistMeView,
    PharmacistRegistrationView,
)

urlpatterns = [
    path(
        "register/pharmacist/",
        PharmacistRegistrationView.as_view(),
        name="pharmacist-register",
    ),
    path(
        "pharmacists/",
        PharmacistListCreateView.as_view(),
        name="pharmacist-list-create",
    ),
    path(
        "pharmacists/<int:pk>/",
        PharmacistDetailView.as_view(),
        name="pharmacist-detail",
    ),
    path(
        "pharmacist/me/",
        PharmacistMeView.as_view(),
        name="pharmacist-me",
    ),
]
