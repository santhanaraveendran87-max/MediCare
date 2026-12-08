from django.urls import path

from .views import (
    ReceptionistAccountDetailAPIView,
    ReceptionistAccountListCreateAPIView,
)


urlpatterns = [
    path(
        "receptionists/",
        ReceptionistAccountListCreateAPIView.as_view(),
        name="receptionist-account-list-create",
    ),
    path(
        "receptionists/<int:pk>/",
        ReceptionistAccountDetailAPIView.as_view(),
        name="receptionist-account-detail",
    ),
]
