from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role, User

from .models import Medicine, Prescription, StockTransaction


class PharmacyModuleTests(APITestCase):
    def setUp(self):
        self.pharmacist_role = Role.objects.create(name="Pharmacist", is_active=True)
        self.patient_role = Role.objects.create(name="Patient", is_active=True)

        self.pharmacist = User.objects.create_user(
            email="pharmacist@medicare.com",
            password="StrongPassword123!",
            first_name="Maya",
            last_name="Lin",
            role=self.pharmacist_role,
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

    def test_prescription_crud_and_dispense_flow(self):
        self.client.force_authenticate(user=self.pharmacist)
        rx_list_url = reverse("pharmacy-prescription-list-create")

        create_resp = self.client.post(
            rx_list_url,
            {
                "patient": self.patient.pk,
                "doctor_name": "Dr. Strange",
                "notes": "Take after food",
                "items": [
                    {
                        "medicine": self.paracetamol.pk,
                        "quantity": 45,
                        "dosage_instructions": "1 tablet twice daily",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        rx_id = create_resp.data["id"]
        self.assertEqual(create_resp.data["patient_name"], "John Smith")
        self.assertEqual(create_resp.data["total_amount"], "225.00")

        dispense_url = reverse("pharmacy-prescription-dispense", kwargs={"pk": rx_id})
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

        # Cannot delete dispensed prescription
        detail_url = reverse("pharmacy-prescription-detail", kwargs={"pk": rx_id})
        self.assertEqual(self.client.delete(detail_url).status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_dispense_expired_or_insufficient_stock_medicine(self):
        self.client.force_authenticate(user=self.pharmacist)
        rx_list_url = reverse("pharmacy-prescription-list-create")

        expired_rx = self.client.post(
            rx_list_url,
            {
                "patient_name": "Jane Doe",
                "items": [{"medicine": self.expired_med.pk, "quantity": 2}],
            },
            format="json",
        )
        self.assertEqual(expired_rx.status_code, status.HTTP_201_CREATED)
        dispense_expired = self.client.post(
            reverse("pharmacy-prescription-dispense", kwargs={"pk": expired_rx.data["id"]}),
            {},
            format="json",
        )
        self.assertEqual(dispense_expired.status_code, status.HTTP_400_BAD_REQUEST)
        self.expired_med.refresh_from_db()
        self.assertEqual(self.expired_med.stock_quantity, 20)

        short_rx = self.client.post(
            rx_list_url,
            {
                "patient_name": "Jane Doe",
                "items": [{"medicine": self.low_stock_med.pk, "quantity": 10}],
            },
            format="json",
        )
        self.assertEqual(short_rx.status_code, status.HTTP_201_CREATED)
        dispense_short = self.client.post(
            reverse("pharmacy-prescription-dispense", kwargs={"pk": short_rx.data["id"]}),
            {},
            format="json",
        )
        self.assertEqual(dispense_short.status_code, status.HTTP_400_BAD_REQUEST)
        self.low_stock_med.refresh_from_db()
        self.assertEqual(self.low_stock_med.stock_quantity, 5)
