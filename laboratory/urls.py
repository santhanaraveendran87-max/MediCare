from django.urls import path
from .views import (
    ConsultationLabOrderCreateAPIView,
    LabOrderDetailAPIView,
    LabOrderListAPIView,
    LabOrderReportAPIView,
    LabOrderStatusAPIView,
    LabTestListCreateAPIView,
)


urlpatterns = [

    path(
        "consultations/<int:consultation_id>/lab-orders/",
        ConsultationLabOrderCreateAPIView.as_view(),
        name="consultation-lab-order-create",
    ),
    path(
        "lab-orders/",
        LabOrderListAPIView.as_view(),
        name="lab-order-list",
    ),
    path(
        "lab-orders/<int:pk>/",
        LabOrderDetailAPIView.as_view(),
        name="lab-order-detail",
    ),
    path(
        "lab-orders/<int:pk>/status/",
        LabOrderStatusAPIView.as_view(),
        name="lab-order-status",
    ),
    path(
        "lab-orders/<int:pk>/report/",
        LabOrderReportAPIView.as_view(),
        name="lab-order-report-upload",
    ),

    path(
        "lab-tests/",
        LabTestListCreateAPIView.as_view(),
        name="lab-test-list-create"
    ),

]
