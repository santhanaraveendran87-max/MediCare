from django.urls import path
from .views import LabTestListCreateAPIView


urlpatterns = [

    path(
        "lab-tests/",
        LabTestListCreateAPIView.as_view(),
        name="lab-test-list-create"
    ),

]