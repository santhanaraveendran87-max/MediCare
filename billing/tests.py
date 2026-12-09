from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role, User
from appointments.models import Appointment
from consultations.models import Consultation
from doctors.models import Doctor
from patients.models import PatientProfile
from pharmacy.models import Medicine, Prescription, PrescriptionItem
from prescriptions.services.clinical_prescriptions import create_clinical_prescription

from .models import Invoice, Payment


class PharmacyBillingModuleTests(APITestCase):
    def setUp(self):
        self.pharmacist_role = Role.objects.create(name="Pharmacist", is_active=True)
        self.doctor_role = Role.objects.create(name="Doctor", is_active=True)
        self.patient_role = Role.objects.create(name="Patient", is_active=True)

        self.pharmacist = User.objects.create_user(
            email="billing-pharma@medicare.com",
            password="StrongPassword123!",
            first_name="Maya",
            last_name="Lin",
            role=self.pharmacist_role,
        )
        self.pending_pharmacist = User.objects.create_user(
            email="pending-pharma@medicare.com",
            password="StrongPassword123!",
            first_name="Pending",
            last_name="Pharma",
            role=self.pharmacist_role,
            is_active=False,
            registration_status=User.RegistrationStatus.PENDING,
        )
        self.doctor = User.objects.create_user(
            email="billing-doctor@medicare.com",
            password="StrongPassword123!",
            first_name="Avery",
            last_name="Stone",
            role=self.doctor_role,
        )
        self.patient_user = User.objects.create_user(
            email="rahul@medicare.com",
            password="StrongPassword123!",
            first_name="Rahul",
            last_name="Sharma",
            role=self.patient_role,
        )
        self.patient_profile = PatientProfile.objects.create(
            user=self.patient_user,
            dob="1995-05-15",
            gender=PatientProfile.Gender.MALE,
            address="12 MG Road",
            pincode="560001",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            emergency_contact="9876543210",
        )

        expiry = timezone.localdate() + timedelta(days=180)
        self.paracetamol = Medicine.objects.create(
            name="Paracetamol",
            manufacturer="MediLabs",
            price="2.00",
            stock_quantity=50,
            low_stock_threshold=10,
            expiry_date=expiry,
        )
        self.cetirizine = Medicine.objects.create(
            name="Cetirizine",
            manufacturer="AllergyCare",
            price="3.00",
            stock_quantity=50,
            low_stock_threshold=10,
            expiry_date=expiry,
        )
        self.amoxicillin = Medicine.objects.create(
            name="Amoxicillin",
            manufacturer="BioCare",
            price="5.00",
            stock_quantity=50,
            low_stock_threshold=10,
            expiry_date=expiry,
        )

        self.prescription = Prescription.objects.create(
            patient=self.patient_user,
            patient_name="Rahul",
            doctor=self.doctor,
            doctor_name="Dr. Avery Stone",
            notes="Complete full course",
        )
        PrescriptionItem.objects.create(
            prescription=self.prescription,
            medicine=self.paracetamol,
            quantity=10,
            dosage_instructions="500mg Twice daily for 5 days",
        )
        PrescriptionItem.objects.create(
            prescription=self.prescription,
            medicine=self.cetirizine,
            quantity=5,
            dosage_instructions="10mg Once daily for 5 days",
        )
        PrescriptionItem.objects.create(
            prescription=self.prescription,
            medicine=self.amoxicillin,
            quantity=10,
            dosage_instructions="500mg Twice daily for 5 days",
        )

    def _dispense_prescription(self):
        self.client.force_authenticate(user=self.pharmacist)
        resp = self.client.post(
            reverse("pharmacy-prescription-dispense", kwargs={"pk": self.prescription.pk}),
            {"notes": "Dispensed all items"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return resp

    def test_billing_permissions_and_undispensed_validation(self):
        generate_url = reverse("invoice-generate")

        self.assertEqual(
            self.client.post(
                generate_url, {"prescription_id": self.prescription.pk}, format="json"
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        for non_pharmacist in (self.patient_user, self.doctor, self.pending_pharmacist):
            self.client.force_authenticate(user=non_pharmacist)
            resp = self.client.post(
                generate_url, {"prescription_id": self.prescription.pk}, format="json"
            )
            self.assertIn(
                resp.status_code,
                (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
            )

        self.client.force_authenticate(user=self.pharmacist)
        undispensed_resp = self.client.post(
            generate_url, {"prescription_id": self.prescription.pk}, format="json"
        )
        self.assertEqual(undispensed_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_dispense_generate_invoice_download_and_payment_locking_flow(self):
        self._dispense_prescription()

        # Verify stock deduction
        self.paracetamol.refresh_from_db()
        self.cetirizine.refresh_from_db()
        self.amoxicillin.refresh_from_db()
        self.assertEqual(self.paracetamol.stock_quantity, 40)
        self.assertEqual(self.cetirizine.stock_quantity, 45)
        self.assertEqual(self.amoxicillin.stock_quantity, 40)

        # Generate invoice
        self.client.force_authenticate(user=self.pharmacist)
        generate_url = reverse("invoice-generate")
        inv_resp = self.client.post(
            generate_url,
            {
                "prescription_id": self.prescription.pk,
                "tax_amount": "0.00",
                "discount_amount": "0.00",
                "notes": "Pharmacy counter bill",
            },
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED)
        data = inv_resp.data
        self.assertTrue(data["invoice_number"].startswith("INV-"))
        self.assertEqual(data["patient_name"], "Rahul")
        self.assertEqual(data["patient_id"], self.patient_profile.pk)
        self.assertEqual(data["prescription"], self.prescription.pk)
        self.assertEqual(data["subtotal"], "85.00")
        self.assertEqual(data["grand_total"], "85.00")
        self.assertEqual(data["payment_status"], Invoice.PaymentStatus.PENDING)
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["items"][0]["medicine_name"], "Paracetamol")
        self.assertEqual(data["items"][0]["manufacturer"], "MediLabs")
        self.assertEqual(data["items"][0]["total_price"], "20.00")
        self.assertEqual(data["items"][1]["total_price"], "15.00")
        self.assertEqual(data["items"][2]["total_price"], "50.00")

        invoice_id = data["id"]

        # Duplicate invoice for same prescription is blocked
        dup_resp = self.client.post(
            generate_url, {"prescription_id": self.prescription.pk}, format="json"
        )
        self.assertEqual(dup_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Printable / downloadable invoice
        download_url = reverse("invoice-download", kwargs={"pk": invoice_id})
        html_resp = self.client.get(f"{download_url}?download=true")
        self.assertEqual(html_resp.status_code, status.HTTP_200_OK)
        self.assertIn("attachment; filename=", html_resp["Content-Disposition"])
        self.assertIn(data["invoice_number"], html_resp.content.decode("utf-8"))
        self.assertIn("Paracetamol", html_resp.content.decode("utf-8"))
        self.assertIn("85.00", html_resp.content.decode("utf-8"))

        # List & filter unpaid invoices
        list_resp = self.client.get(
            f"{reverse('invoice-list-create')}?payment_status=pending"
        )
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(list_resp.data["count"], 1)

        # Mismatched payment amount rejected
        pay_url = reverse("invoice-pay", kwargs={"pk": invoice_id})
        bad_pay = self.client.post(
            pay_url,
            {"payment_method": Payment.Method.UPI, "amount": "50.00"},
            format="json",
        )
        self.assertEqual(bad_pay.status_code, status.HTTP_400_BAD_REQUEST)

        # Record full UPI payment
        pay_resp = self.client.post(
            pay_url,
            {
                "payment_method": Payment.Method.UPI,
                "transaction_reference": "UPI-TXN-998877",
                "notes": "Paid via GPay",
            },
            format="json",
        )
        self.assertEqual(pay_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_resp.data["invoice"]["status"], Invoice.Status.PAID)
        self.assertEqual(
            pay_resp.data["invoice"]["payment_status"], Invoice.PaymentStatus.PAID
        )
        self.assertEqual(pay_resp.data["payment"]["payment_method"], Payment.Method.UPI)
        self.assertEqual(pay_resp.data["payment"]["amount"], "85.00")

        # Duplicate payment blocked
        dup_pay = self.client.post(
            pay_url, {"payment_method": Payment.Method.CASH}, format="json"
        )
        self.assertEqual(dup_pay.status_code, status.HTTP_400_BAD_REQUEST)

        # Paid invoice cannot be edited or deleted
        detail_url = reverse("invoice-detail", kwargs={"pk": invoice_id})
        self.assertEqual(
            self.client.patch(
                detail_url, {"notes": "Tampered"}, format="json"
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.delete(detail_url).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Payments list endpoint
        payments_resp = self.client.get(reverse("payment-list"))
        self.assertEqual(payments_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(payments_resp.data["count"], 1)

    def test_unpaid_invoice_can_be_updated_with_tax_and_discount(self):
        self._dispense_prescription()
        self.client.force_authenticate(user=self.pharmacist)

        inv_resp = self.client.post(
            reverse("invoice-list-create"),
            {"prescription_id": self.prescription.pk},
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED)
        invoice_id = inv_resp.data["id"]

        patch_resp = self.client.patch(
            reverse("invoice-detail", kwargs={"pk": invoice_id}),
            {"tax_amount": "10.00", "discount_amount": "5.00"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["subtotal"], "85.00")
        self.assertEqual(patch_resp.data["grand_total"], "90.00")

    def test_clinical_prescription_to_pharmacy_dispense_and_billing_integration(self):
        doctor_profile = Doctor.objects.create(
            user=self.doctor,
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="300.00",
        )
        appointment = Appointment.objects.create(
            patient=self.patient_profile,
            doctor=doctor_profile,
            date=timezone.localdate(),
            start_time="11:00",
            end_time="11:30",
            token_number=1,
            reason="Fever",
            status=Appointment.Status.IN_CONSULTATION,
            booked_by=self.patient_user,
        )
        consultation = Consultation.objects.create(
            appointment=appointment,
            symptoms="Fever and body ache",
            diagnosis="Viral fever",
        )
        clinical_rx = create_clinical_prescription(
            consultation_id=consultation.pk,
            doctor=self.doctor,
            medicines=[
                {
                    "medicine_id": self.paracetamol.pk,
                    "dosage": "500mg",
                    "frequency": "Twice daily",
                    "duration_days": 5,
                    "quantity": 10,
                    "instructions": "After food",
                }
            ],
            notes="Rest well",
        )

        self.client.force_authenticate(user=self.pharmacist)
        pending_resp = self.client.get(reverse("pharmacy-prescription-pending"))
        self.assertEqual(pending_resp.status_code, status.HTTP_200_OK)
        matching = [
            row for row in pending_resp.data["results"] if row["id"] == clinical_rx.pk
        ]
        self.assertEqual(len(matching), 1)
        rx_data = matching[0]
        self.assertEqual(rx_data["consultation_id"], consultation.pk)
        self.assertEqual(rx_data["appointment_id"], appointment.pk)
        self.assertEqual(rx_data["items"][0]["dosage"], "500mg")
        self.assertEqual(rx_data["items"][0]["frequency"], "Twice daily")
        self.assertEqual(rx_data["items"][0]["duration"], "5 days")

        dispense_resp = self.client.post(
            reverse("pharmacy-prescription-dispense", kwargs={"pk": clinical_rx.pk}),
            {"notes": "Dispensed clinical rx"},
            format="json",
        )
        self.assertEqual(dispense_resp.status_code, status.HTTP_200_OK)

        inv_resp = self.client.post(
            reverse("invoice-generate"),
            {"prescription_id": clinical_rx.pk},
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(inv_resp.data["appointment"], appointment.pk)
        self.assertEqual(inv_resp.data["subtotal"], "20.00")
        self.assertEqual(inv_resp.data["grand_total"], "20.00")

        pay_resp = self.client.post(
            reverse("invoice-pay", kwargs={"pk": inv_resp.data["id"]}),
            {"payment_method": Payment.Method.CASH},
            format="json",
        )
        self.assertEqual(pay_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_resp.data["invoice"]["payment_status"], Invoice.PaymentStatus.PAID)
