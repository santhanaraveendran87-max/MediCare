from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role, User

from .models import Medicine, Prescription, PrescriptionItem, StockTransaction


class PharmacyModuleTests(APITestCase):
    def setUp(self):
        self.pharmacist_role = Role.objects.create(name="Pharmacist", is_active=True)
        self.doctor_role = Role.objects.create(name="Doctor", is_active=True)
        self.patient_role = Role.objects.create(name="Patient", is_active=True)

        self.pharmacist = User.objects.create_user(
            email="pharmacist@medicare.com",
            password="StrongPassword123!",
            first_name="Maya",
            last_name="Lin",
            role=self.pharmacist_role,
        )
        self.doctor = User.objects.create_user(
            email="doctor@medicare.com",
            password="StrongPassword123!",
            first_name="Stephen",
            last_name="Strange",
            role=self.doctor_role,
        )
        self.patient = User.objects.create_user(
            email="patient@medicare.com",
            password="StrongPassword123!",
            first_name="John",
            last_name="Smith",
            role=self.patient_role,
        )

        today = timezone.localdate()
        self.paracetamol = Medicine.objects.create(
            name="Paracetamol 500mg",
            manufacturer="MediLabs",
            batch_number="PCM-001",
            price="5.00",
            stock_quantity=50,
            low_stock_threshold=10,
            expiry_date=today + timedelta(days=180),
        )
        self.low_stock_med = Medicine.objects.create(
            name="Amoxicillin 250mg",
            generic_name="Amoxicillin",
            manufacturer="BioCare",
            batch_number="AMX-002",
            price="12.50",
            stock_quantity=5,
            low_stock_threshold=10,
            expiry_date=today + timedelta(days=15),
        )
        self.expired_med = Medicine.objects.create(
            name="Expired Cough Syrup",
            manufacturer="OldPharma",
            batch_number="EXP-003",
            price="8.00",
            stock_quantity=20,
            low_stock_threshold=5,
            expiry_date=today - timedelta(days=2),
        )

    def test_pharmacy_endpoints_require_pharmacist_or_admin(self):
        url = reverse("medicine-list-create")
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.patient)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_medicine_crud(self):
        self.client.force_authenticate(user=self.pharmacist)
        list_url = reverse("medicine-list-create")
        today = timezone.localdate()

        create_resp = self.client.post(
            list_url,
            {
                "name": "Ibuprofen 400mg",
                "description": "Pain relief",
                "manufacturer": "HealCorp",
                "batch_number": "IBU-100",
                "price": "7.50",
                "stock_quantity": 30,
                "low_stock_threshold": 8,
                "expiry_date": (today + timedelta(days=90)).isoformat(),
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        med_id = create_resp.data["id"]

        detail_url = reverse("medicine-detail", kwargs={"pk": med_id})
        patch_resp = self.client.patch(detail_url, {"price": "8.00"}, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["price"], "8.00")

        del_resp = self.client.delete(detail_url)
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)

    def test_manage_medicine_stock_and_audit_log(self):
        self.client.force_authenticate(user=self.pharmacist)
        stock_url = reverse("medicine-stock-manage", kwargs={"pk": self.paracetamol.pk})

        restock_resp = self.client.post(
            stock_url,
            {"action": "restock", "quantity": 25, "notes": "Monthly delivery"},
            format="json",
        )
        self.assertEqual(restock_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(restock_resp.data["medicine"]["stock_quantity"], 75)
        self.assertEqual(restock_resp.data["transaction"]["quantity_changed"], 25)

        over_deduct_resp = self.client.post(
            stock_url,
            {"action": "deduct", "quantity": 100},
            format="json",
        )
        self.assertEqual(over_deduct_resp.status_code, status.HTTP_400_BAD_REQUEST)

        tx_list_resp = self.client.get(reverse("stock-transaction-list"))
        self.assertEqual(tx_list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(tx_list_resp.data["count"], 1)

    def test_low_stock_and_expiry_monitoring(self):
        self.client.force_authenticate(user=self.pharmacist)

        low_resp = self.client.get(reverse("low-stock"))
        self.assertEqual(low_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(low_resp.data["count"], 1)
        self.assertEqual(low_resp.data["results"][0]["id"], self.low_stock_med.id)

        expiring_resp = self.client.get(reverse("expiring-medicines"))
        self.assertEqual(expiring_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(expiring_resp.data["count"], 1)
        self.assertEqual(expiring_resp.data["results"][0]["id"], self.low_stock_med.id)

        expired_resp = self.client.get(reverse("expired-medicines"))
        self.assertEqual(expired_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(expired_resp.data["count"], 1)
        self.assertEqual(expired_resp.data["results"][0]["id"], self.expired_med.id)

        alerts_resp = self.client.get(reverse("pharmacy-alerts"))
        self.assertEqual(alerts_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(alerts_resp.data["summary"]["low_stock_count"], 1)
        self.assertEqual(alerts_resp.data["summary"]["expiring_soon_count"], 1)
        self.assertEqual(alerts_resp.data["summary"]["expired_count"], 1)
        dashboard_resp = self.client.get(reverse("pharmacist-dashboard"))
        self.assertEqual(dashboard_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(dashboard_resp.data["summary"]["low_stock_count"], 1)

    def test_medicine_search_low_stock_and_expiry_filters(self):
        self.client.force_authenticate(user=self.pharmacist)
        response = self.client.get(
            reverse("medicine-list-create"),
            {
                "search": "amoxicillin",
                "low_stock": "true",
                "expiry_before": (
                    timezone.localdate() + timedelta(days=30)
                ).isoformat(),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], self.low_stock_med.pk)

    def test_pharmacist_cannot_create_or_modify_prescriptions(self):
        rx = Prescription.objects.create(
            patient=self.patient,
            patient_name="John Smith",
            doctor=self.doctor,
            doctor_name="Dr. Stephen Strange",
            notes="Take after food",
        )
        PrescriptionItem.objects.create(
            prescription=rx,
            medicine=self.paracetamol,
            quantity=2,
            dosage_instructions="500mg twice daily for 5 days",
        )

        rx_list_url = reverse("pharmacy-prescription-list")
        self.client.force_authenticate(user=self.pharmacist)
        self.assertEqual(
            self.client.post(
                rx_list_url,
                {
                    "patient": self.patient.pk,
                    "items": [{"medicine": self.paracetamol.pk, "quantity": 2}],
                },
                format="json",
            ).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

        detail_url = reverse("pharmacy-prescription-detail", kwargs={"pk": rx.pk})
        self.assertEqual(
            self.client.patch(
                detail_url,
                {"notes": "Changed by pharmacist"},
                format="json",
            ).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.client.delete(detail_url).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

        pending_resp = self.client.get(reverse("pharmacy-prescription-pending"))
        self.assertEqual(pending_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pending_resp.data["count"], 1)
        self.assertEqual(pending_resp.data["results"][0]["patient_id"], self.patient.pk)
        self.assertEqual(pending_resp.data["results"][0]["doctor_name"], "Dr. Stephen Strange")

        # Non-pharmacists cannot view or dispense pharmacy prescriptions
        for non_pharmacist in (self.patient, self.doctor):
            self.client.force_authenticate(user=non_pharmacist)
            self.assertEqual(
                self.client.get(rx_list_url).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.post(
                    reverse("pharmacy-prescription-dispense", kwargs={"pk": rx.pk}),
                    {},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_prescription_view_and_dispense_flow(self):
        rx = Prescription.objects.create(
            patient=self.patient,
            patient_name="John Smith",
            doctor=self.doctor,
            doctor_name="Dr. Strange",
            notes="Take after food",
        )
        PrescriptionItem.objects.create(
            prescription=rx,
            medicine=self.paracetamol,
            quantity=45,
            dosage_instructions="1 tablet twice daily",
            unit_price=self.paracetamol.price,
        )

        self.client.force_authenticate(user=self.pharmacist)
        list_resp = self.client.get(reverse("pharmacy-prescription-list"))
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(list_resp.data["results"][0]["patient_name"], "John Smith")
        self.assertEqual(list_resp.data["results"][0]["total_amount"], "225.00")

        dispense_url = reverse("pharmacy-prescription-dispense", kwargs={"pk": rx.pk})
        dispense_resp = self.client.post(dispense_url, {"notes": "Handed over"}, format="json")
        self.assertEqual(dispense_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(dispense_resp.data["prescription"]["status"], Prescription.Status.DISPENSED)
        self.assertEqual(dispense_resp.data["prescription"]["dispensed_by"], self.pharmacist.pk)
        self.assertEqual(len(dispense_resp.data["low_stock_warnings"]), 1)

        self.paracetamol.refresh_from_db()
        self.assertEqual(self.paracetamol.stock_quantity, 5)
        self.assertTrue(
            StockTransaction.objects.filter(
                medicine=self.paracetamol,
                transaction_type=StockTransaction.TransactionType.DISPENSE,
                quantity_changed=-45,
            ).exists()
        )

        # Cannot dispense twice
        second_dispense = self.client.post(dispense_url, {}, format="json")
        self.assertEqual(second_dispense.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_dispense_expired_or_insufficient_stock_medicine(self):
        expired_rx = Prescription.objects.create(patient_name="Jane Doe", doctor=self.doctor)
        PrescriptionItem.objects.create(
            prescription=expired_rx,
            medicine=self.expired_med,
            quantity=2,
        )

        short_rx = Prescription.objects.create(patient_name="Jane Doe", doctor=self.doctor)
        PrescriptionItem.objects.create(
            prescription=short_rx,
            medicine=self.low_stock_med,
            quantity=10,
        )

        self.client.force_authenticate(user=self.pharmacist)
        dispense_expired = self.client.post(
            reverse("pharmacy-prescription-dispense", kwargs={"pk": expired_rx.pk}),
            {},
            format="json",
        )
        self.assertEqual(dispense_expired.status_code, status.HTTP_400_BAD_REQUEST)
        self.expired_med.refresh_from_db()
        self.assertEqual(self.expired_med.stock_quantity, 20)

        dispense_short = self.client.post(
            reverse("pharmacy-prescription-dispense", kwargs={"pk": short_rx.pk}),
            {},
            format="json",
        )
        self.assertEqual(dispense_short.status_code, status.HTTP_400_BAD_REQUEST)
        self.low_stock_med.refresh_from_db()
        self.assertEqual(self.low_stock_med.stock_quantity, 5)

    def test_stock_and_quantities_must_be_greater_than_zero(self):
        self.client.force_authenticate(user=self.pharmacist)
        list_url = reverse("medicine-list-create")
        detail_url = reverse("medicine-detail", kwargs={"pk": self.paracetamol.pk})
        stock_url = reverse("medicine-stock-manage", kwargs={"pk": self.paracetamol.pk})
        expiry = (timezone.localdate() + timedelta(days=90)).isoformat()

        base_med = {
            "name": "Cetirizine 10mg",
            "manufacturer": "HealCorp",
            "price": "4.50",
            "stock_quantity": 10,
            "low_stock_threshold": 5,
            "expiry_date": expiry,
        }

        for invalid_stock in (0, -5):
            resp = self.client.post(
                list_url,
                {**base_med, "stock_quantity": invalid_stock},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("stock_quantity", resp.data)

        missing_stock_payload = {k: v for k, v in base_med.items() if k != "stock_quantity"}
        missing_stock_resp = self.client.post(list_url, missing_stock_payload, format="json")
        self.assertEqual(missing_stock_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("stock_quantity", missing_stock_resp.data)

        zero_threshold_resp = self.client.post(
            list_url,
            {**base_med, "low_stock_threshold": 0},
            format="json",
        )
        self.assertEqual(zero_threshold_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("low_stock_threshold", zero_threshold_resp.data)

        patch_zero_stock = self.client.patch(detail_url, {"stock_quantity": 0}, format="json")
        self.assertEqual(patch_zero_stock.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("stock_quantity", patch_zero_stock.data)

        patch_zero_threshold = self.client.patch(
            detail_url, {"low_stock_threshold": 0}, format="json"
        )
        self.assertEqual(patch_zero_threshold.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("low_stock_threshold", patch_zero_threshold.data)

        for action in ("restock", "deduct", "set", "expired_removal"):
            for invalid_qty in (0, -1):
                stock_resp = self.client.post(
                    stock_url,
                    {"action": action, "quantity": invalid_qty},
                    format="json",
                )
                self.assertEqual(stock_resp.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn("quantity", stock_resp.data)
