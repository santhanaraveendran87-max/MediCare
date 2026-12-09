from datetime import date, time, timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from appointments.models import Appointment
from consultations.models import Consultation
from doctors.models import Doctor
from laboratory.models import LabTest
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

    def test_appointment_invoice_endpoint_uses_appointment_from_path(self):
        response = self.client.post(
            reverse(
                "appointment-invoice-create",
                kwargs={"appointment_id": self.appointment.pk},
            ),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["patient"], self.patient.pk)
        self.assertEqual(response.data["appointment"], self.appointment.pk)
        self.assertEqual(response.data["amount"], "500.00")

        payment = self.client.post(
            reverse("invoice-pay-api", kwargs={"pk": response.data["id"]}),
            {"payment_method": Payment.Method.CASH},
            format="json",
        )
        self.assertEqual(payment.status_code, status.HTTP_201_CREATED)
        invoice_list = self.client.get(reverse("invoice-list"))
        self.assertEqual(invoice_list.status_code, status.HTTP_200_OK)
        self.assertEqual(invoice_list.data["count"], 1)
        filtered = self.client.get(
            reverse("invoice-list"),
            {
                "payment_method": Payment.Method.CASH,
                "date_from": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(filtered.data["count"], 1)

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
