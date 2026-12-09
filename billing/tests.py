from datetime import date, time, timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from appointments.models import Appointment
from doctors.models import Doctor
from laboratory.models import LabTest
from patients.models import PatientProfile
from pharmacy.models import Medicine, Prescription, PrescriptionItem

from .models import Invoice, Payment


def add_permissions(role, *items):
    for module, action in items:
        permission, _ = Permission.objects.get_or_create(
            module=module,
            action=action,
        )
        role.permissions.add(permission)


@override_settings(DEBUG=False, RECEPTIONIST_API_TEST_MODE=False)
class BillingAPITests(APITestCase):
    def setUp(self):
        self.receptionist_role = Role.objects.create(name="Receptionist")
        add_permissions(
            self.receptionist_role,
            ("billing", "create"),
            ("billing", "view"),
            ("billing", "update"),
            ("billing", "record_payment"),
            ("appointments", "view_receptionist_dashboard"),
        )
        self.patient_role = Role.objects.create(name="Patient")
        self.doctor_role = Role.objects.create(name="Doctor")

        self.receptionist = User.objects.create_user(
            email="billing-receptionist@example.test",
            password="Secure-Reception-Pass!2026",
            first_name="Rita",
            last_name="Receptionist",
            role=self.receptionist_role,
        )
        self.patient_user = User.objects.create_user(
            email="billing-patient@example.test",
            password="Secure-Patient-Pass!2026",
            first_name="Asha",
            last_name="Patient",
            phone="9876543210",
            role=self.patient_role,
        )
        self.patient = PatientProfile.objects.create(
            user=self.patient_user,
            dob=date(1992, 3, 15),
            gender=PatientProfile.Gender.FEMALE,
            address="12 Clinic Road",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )
        self.other_patient_user = User.objects.create_user(
            email="billing-patient-two@example.test",
            password="Secure-Patient-Pass!2026",
            first_name="Vikram",
            last_name="Patient",
            phone="9876543220",
            role=self.patient_role,
        )
        self.other_patient = PatientProfile.objects.create(
            user=self.other_patient_user,
            dob=date(1990, 5, 10),
            gender=PatientProfile.Gender.MALE,
            address="15 Clinic Road",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543221",
        )
        self.doctor_user = User.objects.create_user(
            email="billing-doctor@example.test",
            password="Secure-Doctor-Pass!2026",
            first_name="Arun",
            last_name="Menon",
            role=self.doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=6,
            consultation_fee=Decimal("500.00"),
        )
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            date=timezone.localdate(),
            start_time=time(10, 0),
            end_time=time(10, 30),
            token_number=1,
            reason="Fever",
            status=Appointment.Status.COMPLETED,
            booked_by=self.receptionist,
        )
        self.lab_test = LabTest.objects.create(
            name="CBC",
            price=Decimal("350.00"),
            description="Complete blood count",
        )
        self.medicine = Medicine.objects.create(
            name="Paracetamol",
            manufacturer="MediCorp",
            price=Decimal("25.00"),
            stock_quantity=50,
            expiry_date=timezone.localdate() + timedelta(days=180),
        )
        self.prescription = Prescription.objects.create(
            patient=self.patient_user,
            patient_name="Asha Patient",
            doctor=self.doctor_user,
            doctor_name="Arun Menon",
        )
        PrescriptionItem.objects.create(
            prescription=self.prescription,
            medicine=self.medicine,
            quantity=4,
            unit_price=Decimal("25.00"),
        )
        self.client.force_authenticate(user=self.receptionist)

    def test_generate_invoice_calculates_totals_from_appointment_lab_and_medicine(self):
        response = self.client.post(
            reverse("billing-invoice-list-create"),
            {
                "appointment": self.appointment.pk,
                "lab_test_ids": [self.lab_test.pk],
                "prescription_id": self.prescription.pk,
                "notes": "Full visit charges",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["patient"], self.patient.pk)
        self.assertEqual(response.data["consultation_fee"], "500.00")
        self.assertEqual(response.data["laboratory_charges"], "350.00")
        self.assertEqual(response.data["medicine_charges"], "100.00")
        self.assertEqual(response.data["amount"], "950.00")
        self.assertEqual(response.data["status"], Invoice.Status.ISSUED)
        self.assertEqual(len(response.data["items"]), 3)

    def test_generate_invoice_rejects_server_managed_fields_and_patient_mismatch(self):
        protected = self.client.post(
            reverse("billing-invoice-list-create"),
            {
                "patient": self.patient.pk,
                "consultation_fee": "200.00",
                "amount": "1.00",
                "status": Invoice.Status.PAID,
            },
            format="json",
        )
        mismatch = self.client.post(
            reverse("billing-invoice-list-create"),
            {
                "patient": self.other_patient.pk,
                "appointment": self.appointment.pk,
                "consultation_fee": "500.00",
            },
            format="json",
        )

        self.assertEqual(protected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST)

    def test_filter_invoices_by_paid_and_unpaid_status(self):
        issued = self.client.post(
            reverse("billing-invoice-list-create"),
            {"patient": self.patient.pk, "consultation_fee": "400.00"},
            format="json",
        )
        paid = self.client.post(
            reverse("billing-invoice-list-create"),
            {"patient": self.other_patient.pk, "laboratory_charges": "250.00"},
            format="json",
        )
        self.client.post(
            reverse("billing-invoice-pay", args=[paid.data["id"]]),
            {"payment_method": Payment.Method.UPI, "transaction_reference": "UPI123"},
            format="json",
        )

        unpaid_list = self.client.get(
            reverse("billing-invoice-list-create"),
            {"status": "unpaid"},
        )
        paid_list = self.client.get(
            reverse("billing-invoice-list-create"),
            {"status": "paid"},
        )
        detail = self.client.get(
            reverse("billing-invoice-detail", args=[issued.data["id"]]),
        )

        self.assertEqual(unpaid_list.status_code, status.HTTP_200_OK)
        self.assertEqual(unpaid_list.data["count"], 1)
        self.assertEqual(unpaid_list.data["results"][0]["id"], issued.data["id"])
        self.assertEqual(paid_list.status_code, status.HTTP_200_OK)
        self.assertEqual(paid_list.data["count"], 1)
        self.assertEqual(paid_list.data["results"][0]["id"], paid.data["id"])
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["amount"], "400.00")

    def test_record_payment_prevents_duplicates_and_updates_dashboard(self):
        created = self.client.post(
            reverse("billing-invoice-list-create"),
            {
                "patient": self.patient.pk,
                "consultation_fee": "300.00",
                "medicine_charges": "150.00",
            },
            format="json",
        )
        invoice_id = created.data["id"]

        dashboard_before = self.client.get(reverse("receptionist-dashboard"))
        self.assertEqual(dashboard_before.status_code, status.HTTP_200_OK)
        self.assertTrue(dashboard_before.data["billing"]["available"])
        self.assertEqual(
            dashboard_before.data["billing"]["unpaid_invoice_count"],
            1,
        )
        self.assertEqual(
            dashboard_before.data["billing"]["outstanding_amount"],
            "450.00",
        )
        self.assertEqual(len(dashboard_before.data["billing"]["invoices"]), 1)

        bad_amount = self.client.post(
            reverse("billing-invoice-pay", args=[invoice_id]),
            {"payment_method": Payment.Method.CASH, "amount": "100.00"},
            format="json",
        )
        self.assertEqual(bad_amount.status_code, status.HTTP_400_BAD_REQUEST)

        payment = self.client.post(
            reverse("billing-invoice-pay", args=[invoice_id]),
            {"payment_method": Payment.Method.CARD, "transaction_reference": "CARD99"},
            format="json",
        )
        self.assertEqual(payment.status_code, status.HTTP_201_CREATED)
        self.assertEqual(payment.data["amount"], "450.00")
        self.assertEqual(payment.data["payment_method"], Payment.Method.CARD)

        duplicate = self.client.post(
            reverse("billing-payment-list-create"),
            {"invoice": invoice_id, "payment_method": Payment.Method.CASH},
            format="json",
        )
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)

        void_paid = self.client.post(
            reverse("billing-invoice-void", args=[invoice_id]),
        )
        self.assertEqual(void_paid.status_code, status.HTTP_409_CONFLICT)

        dashboard_after = self.client.get(reverse("receptionist-dashboard"))
        self.assertEqual(dashboard_after.data["billing"]["unpaid_invoice_count"], 0)
        self.assertEqual(dashboard_after.data["billing"]["outstanding_amount"], "0.00")

    def test_billing_permissions_and_patient_scoping(self):
        inv = self.client.post(
            reverse("billing-invoice-list-create"),
            {"patient": self.patient.pk, "consultation_fee": "200.00"},
            format="json",
        ).data["id"]
        other_inv = self.client.post(
            reverse("billing-invoice-list-create"),
            {"patient": self.other_patient.pk, "consultation_fee": "300.00"},
            format="json",
        ).data["id"]

        self.client.force_authenticate(user=self.patient_user)
        patient_list = self.client.get(reverse("billing-invoice-list-create"))
        patient_create = self.client.post(
            reverse("billing-invoice-list-create"),
            {"patient": self.patient.pk, "consultation_fee": "100.00"},
            format="json",
        )
        patient_pay = self.client.post(
            reverse("billing-invoice-pay", args=[inv]),
            {"payment_method": Payment.Method.CASH},
            format="json",
        )
        other_detail = self.client.get(
            reverse("billing-invoice-detail", args=[other_inv]),
        )

        self.assertEqual(patient_list.status_code, status.HTTP_200_OK)
        self.assertEqual(patient_list.data["count"], 1)
        self.assertEqual(patient_create.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(patient_pay.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(other_detail.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=self.doctor_user)
        doctor_list = self.client.get(reverse("billing-invoice-list-create"))
        self.assertEqual(doctor_list.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=None)
        unauth = self.client.get(reverse("billing-invoice-list-create"))
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)
