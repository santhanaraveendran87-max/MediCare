from django.urls import path

from .views import (
    ExpiredMedicineView,
    ExpiringMedicineView,
    LowStockMedicineView,
    MedicineDetailView,
    MedicineListCreateView,
    MedicineStockManageView,
    PendingPrescriptionListView,
    PharmacyAlertsSummaryView,
    PrescriptionDetailView,
    PrescriptionDispenseView,
    PrescriptionListView,
    StockTransactionListView,
)

urlpatterns = [
    # Medicine CRUD
    path("medicines/", MedicineListCreateView.as_view(), name="medicine-list-create"),
    path("medicines/<int:pk>/", MedicineDetailView.as_view(), name="medicine-detail"),

    # Medicine stock management & monitoring
    path(
        "pharmacy/medicines/<int:pk>/stock/",
        MedicineStockManageView.as_view(),
        name="medicine-stock-manage",
    ),
    path(
        "pharmacy/stock-transactions/",
        StockTransactionListView.as_view(),
        name="stock-transaction-list",
    ),
    path("pharmacy/low-stock/", LowStockMedicineView.as_view(), name="low-stock"),
    path("pharmacy/expiring/", ExpiringMedicineView.as_view(), name="expiring-medicines"),
    path("pharmacy/expired/", ExpiredMedicineView.as_view(), name="expired-medicines"),
    path("pharmacy/alerts/", PharmacyAlertsSummaryView.as_view(), name="pharmacy-alerts"),
    path(
        "pharmacy/dashboard/",
        PharmacyAlertsSummaryView.as_view(),
        name="pharmacist-dashboard",
    ),
    path(
        "dashboard/pharmacist/",
        PharmacyAlertsSummaryView.as_view(),
        name="dashboard-pharmacist",
    ),

    # Pharmacist prescription review & dispensing (read-only + dispense)
    path(
        "pharmacy/prescriptions/",
        PrescriptionListView.as_view(),
        name="pharmacy-prescription-list",
    ),
    path(
        "pharmacy/prescriptions/pending/",
        PendingPrescriptionListView.as_view(),
        name="pharmacy-prescription-pending",
    ),
    path(
        "pharmacy/prescriptions/<int:pk>/",
        PrescriptionDetailView.as_view(),
        name="pharmacy-prescription-detail",
    ),
    path(
        "pharmacy/prescriptions/<int:pk>/dispense/",
        PrescriptionDispenseView.as_view(),
        name="pharmacy-prescription-dispense",
    ),
]
