from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from accounts.models import Permission, Role

from rest_framework.test import APITestCase
from rest_framework import status

from .models import LabOrder, LabTest
from notifications.models import Notification
from notifications.services import notify_lab_report_ready
from consultations.models import Consultation
from appointments.models import Appointment
from doctors.models import Doctor
from patients.models import PatientProfile
from accounts.models import Permission, Role
from .validators import (
    MAX_LAB_REPORT_SIZE,
    LabOrderStatus,
    validate_lab_order_status_transition,
    validate_lab_report_pdf,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import serializers
from django.test import SimpleTestCase


User = get_user_model()


@override_settings(CLINICAL_DEV_MODE=False)
class LabTestAPITests(APITestCase):

    def setUp(self):

        # Create admin user
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="TestAdmin123!",
            first_name="Test",
            last_name="Admin"
        )

        # Create normal user
        self.user = User.objects.create_user(
            email="user@example.com",
            password="TestUser123!",
            first_name="Test",
            last_name="User"
        )
        permission = Permission.objects.create(
            module="laboratory",
            action="view",
        )
        role = Role.objects.create(name="LabViewer")
        role.permissions.add(permission)
        self.user.role = role
        self.user.save(update_fields=["role"])

        # Authenticate admin
        self.client.force_authenticate(
            user=self.admin
        )

        # API endpoint
        self.url = reverse("lab-test-list-create")

        # Valid test data
        self.data = {
            "name": "Complete Blood Count",
            "price": "350.00",
            "description": "Measures blood cells."
        }


    # Test laboratory test creation
    def test_create_lab_test(self):

        response = self.client.post(
            self.url,
            self.data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            LabTest.objects.count(),
            1
        )

        self.assertEqual(
            LabTest.objects.first().name,
            "Complete Blood Count"
        )


    # Test laboratory test listing
    def test_list_lab_tests(self):

        LabTest.objects.create(**self.data)

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data["count"],
            1
        )

        self.assertEqual(
            response.data["results"][0]["name"],
            "Complete Blood Count"
        )


    # Test negative price validation
    def test_negative_price(self):

        self.data["price"] = "-200.00"

        response = self.client.post(
            self.url,
            self.data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        self.assertIn("price", response.data)

        self.assertEqual(
            LabTest.objects.count(),
            0
        )


    # Test duplicate name validation
    def test_duplicate_name(self):

        LabTest.objects.create(**self.data)

        self.data["name"] = "complete blood count"

        response = self.client.post(
            self.url,
            self.data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        self.assertIn("name", response.data)

        self.assertEqual(
            LabTest.objects.count(),
            1
        )


    # Test missing required field
    def test_missing_name(self):

        self.data.pop("name")

        response = self.client.post(
            self.url,
            self.data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        self.assertIn("name", response.data)

        self.assertEqual(
            LabTest.objects.count(),
            0
        )


    # Test unauthenticated access
    def test_unauthenticated_access(self):

        self.client.force_authenticate(user=None)

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED
        )


    # Test normal user creation permission
    def test_normal_user_cannot_create(self):

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.post(
            self.url,
            self.data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assertEqual(
            LabTest.objects.count(),
            0
        )


    # Test normal user listing permission
    def test_normal_user_can_list(self):

        self.client.force_authenticate(
            user=self.user
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )


    @override_settings(
        DEBUG=True,
        LOCAL_API_TEST_MODE_ENABLED=True,
        CLINICAL_DEV_MODE=True,
    )
    def test_development_lab_requests_without_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(self.url, self.data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        response = self.client.get(self.url, HTTP_AUTHORIZATION="Bearer invalid-token")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"][0]["name"], self.data["name"])

    @override_settings(
        DEBUG=False,
        LOCAL_API_TEST_MODE_ENABLED=True,
        CLINICAL_DEV_MODE=True,
    )
    def test_development_lab_requests_require_debug(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)
        response = self.client.post(self.url, self.data, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(LabTest.objects.exists())

    # Test pagination
    def test_pagination(self):

        for i in range(1, 8):

            LabTest.objects.create(
                name=f"Lab Test {i}",
                price=100,
                description="Pagination testing."
            )

        response = self.client.get(
            self.url,
            {
                "page": 1,
                "page_size": 3
            }
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data["count"],
            7
        )

        self.assertEqual(
            len(response.data["results"]),
            3
        )

        self.assertIsNotNone(
            response.data["next"]
        )


class LabReportValidationTests(SimpleTestCase):

    def make_pdf(self, name="report.pdf", size=None):
        prefix = b"%PDF-1.7\n"
        suffix = b"\n%%EOF\n"
        if size is None:
            content = prefix + b"1 0 obj\n<<>>\nendobj\n" + suffix
        else:
            padding_size = size - len(prefix) - len(suffix)
            content = prefix + (b" " * padding_size) + suffix
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def test_valid_pdf(self):
        report = self.make_pdf()
        self.assertIs(validate_lab_report_pdf(report), report)

    def test_invalid_extension(self):
        report = self.make_pdf(name="report.txt")
        with self.assertRaises(serializers.ValidationError):
            validate_lab_report_pdf(report)

    def test_pdf_signature_required_for_pdf_filename(self):
        report = SimpleUploadedFile(
            "report.pdf",
            b"not a pdf",
            content_type="application/pdf",
        )
        with self.assertRaises(serializers.ValidationError):
            validate_lab_report_pdf(report)

    def test_empty_file_rejected(self):
        report = SimpleUploadedFile("report.pdf", b"", content_type="application/pdf")
        with self.assertRaises(serializers.ValidationError):
            validate_lab_report_pdf(report)

    def test_oversized_pdf_rejected(self):
        report = self.make_pdf(size=MAX_LAB_REPORT_SIZE + 1)
        with self.assertRaises(serializers.ValidationError):
            validate_lab_report_pdf(report)

    def test_exact_size_limit_accepted(self):
        report = self.make_pdf(size=MAX_LAB_REPORT_SIZE)
        self.assertIs(validate_lab_report_pdf(report), report)

    def test_file_pointer_reset_after_validation(self):
        report = self.make_pdf()
        report.seek(3)
        validate_lab_report_pdf(report)
        self.assertEqual(report.tell(), 3)

    def test_structurally_incomplete_pdf_rejected(self):
        report = SimpleUploadedFile(
            "report.pdf",
            b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n",
            content_type="application/pdf",
        )
        with self.assertRaises(serializers.ValidationError):
            validate_lab_report_pdf(report)


class LabOrderStatusTransitionTests(SimpleTestCase):

    def test_pending_to_in_progress(self):
        status = validate_lab_order_status_transition(
            LabOrderStatus.PENDING,
            LabOrderStatus.IN_PROGRESS,
        )
        self.assertEqual(status, LabOrderStatus.IN_PROGRESS)

    def test_in_progress_to_completed(self):
        status = validate_lab_order_status_transition(
            LabOrderStatus.IN_PROGRESS,
            LabOrderStatus.COMPLETED,
        )
        self.assertEqual(status, LabOrderStatus.COMPLETED)

    def test_completed_cannot_reopen(self):
        with self.assertRaises(serializers.ValidationError):
            validate_lab_order_status_transition(
                LabOrderStatus.COMPLETED,
                LabOrderStatus.PENDING,
            )

    def test_status_skip_rejected(self):
        with self.assertRaises(serializers.ValidationError):
            validate_lab_order_status_transition(
                LabOrderStatus.PENDING,
                LabOrderStatus.COMPLETED,
            )

    def test_invalid_status_rejected(self):
        with self.assertRaises(serializers.ValidationError):
            validate_lab_order_status_transition("Pending", "Cancelled")


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    STORAGES={
        "default": {
            "BACKEND": "django.core.files.storage.InMemoryStorage",
        },
    },
)
class LabOrderAPITests(APITestCase):
    def setUp(self):
        self.doctor_role = Role.objects.create(name="Order Doctor")
        self.lab_role = Role.objects.create(name="Order Lab Technician")
        self.patient_role = Role.objects.create(name="Order Patient")
        self.grant(self.doctor_role, "order_create")
        self.grant(self.doctor_role, "order_view")
        self.grant(self.doctor_role, "report_download")
        self.grant(self.lab_role, "order_view_all")
        self.grant(self.lab_role, "order_update_status")
        self.grant(self.lab_role, "report_upload")
        self.grant(self.lab_role, "report_download")
        self.grant(self.patient_role, "order_view")
        self.grant(self.patient_role, "report_download")

        self.doctor_user = User.objects.create_user(
            email="order-doctor@example.test",
            password="Doctor-Order-Password-2026!",
            first_name="Order",
            last_name="Doctor",
            role=self.doctor_role,
        )
        self.lab_user = User.objects.create_user(
            email="order-lab@example.test",
            password="Lab-Order-Password-2026!",
            first_name="Order",
            last_name="Technician",
            role=self.lab_role,
        )
        self.patient_user = User.objects.create_user(
            email="order-patient@example.test",
            password="Patient-Order-Password-2026!",
            first_name="Order",
            last_name="Patient",
            role=self.patient_role,
        )
        self.other_patient_user = User.objects.create_user(
            email="other-order-patient@example.test",
            password="Patient-Order-Password-2026!",
            first_name="Other",
            last_name="Patient",
            role=self.patient_role,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            specialization="General Medicine",
            qualification="MBBS",
            consultation_fee="500.00",
        )
        self.patient = self.patient_profile(self.patient_user)
        self.other_patient = self.patient_profile(self.other_patient_user)
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            date="2026-12-15",
            start_time="09:00",
            end_time="09:30",
            token_number=1,
            reason="Testing",
            booked_by=self.doctor_user,
        )
        self.consultation = Consultation.objects.create(
            appointment=appointment,
            symptoms="Cough",
            diagnosis="Routine evaluation",
        )
        self.first_test = LabTest.objects.create(
            name="Order CBC",
            price="100.00",
            description="Complete blood count",
        )
        self.second_test = LabTest.objects.create(
            name="Order LFT",
            price="200.00",
            description="Liver function test",
        )

    @staticmethod
    def grant(role, action):
        permission, _ = Permission.objects.get_or_create(
            module="laboratory",
            action=action,
        )
        role.permissions.add(permission)

    @staticmethod
    def patient_profile(user):
        return PatientProfile.objects.create(
            user=user,
            dob="1990-01-01",
            gender=PatientProfile.Gender.OTHER,
            address="Test address",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876500000",
        )

    @staticmethod
    def pdf(name="report.pdf", content=None):
        content = content or b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def create_orders(self):
        self.client.force_authenticate(user=self.doctor_user)
        return self.client.post(
            reverse(
                "consultation-lab-order-create",
                args=[self.consultation.pk],
            ),
            {"laboratory_tests": [self.first_test.pk, self.second_test.pk]},
            format="json",
        )

    def test_doctor_can_create_multiple_orders_atomically(self):
        response = self.create_orders()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(response.data["orders"]), 2)
        self.assertEqual(LabTest.objects.get(pk=self.first_test.pk).orders.count(), 1)

    def test_invalid_test_or_duplicate_order_is_rejected(self):
        self.client.force_authenticate(user=self.doctor_user)
        url = reverse("consultation-lab-order-create", args=[self.consultation.pk])
        missing = self.client.post(url, {"laboratory_tests": [99999]}, format="json")
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(LabTest.objects.get(pk=self.first_test.pk).orders.count(), 0)
        self.assertEqual(self.create_orders().status_code, status.HTTP_201_CREATED)
        duplicate = self.client.post(url, {"laboratory_tests": [self.first_test.pk]}, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.consultation.lab_orders.count(), 2)

    def test_only_consulting_doctor_can_create_orders(self):
        self.client.force_authenticate(user=self.lab_user)
        response = self.client.post(
            reverse("consultation-lab-order-create", args=[self.consultation.pk]),
            {"laboratory_tests": [self.first_test.pk]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_listing_filtering_and_patient_ownership(self):
        self.assertEqual(self.create_orders().status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(user=self.doctor_user)
        response = self.client.get(reverse("lab-order-list"), {"laboratory_test": self.first_test.pk})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

        self.client.force_authenticate(user=self.other_patient_user)
        self.assertEqual(self.client.get(reverse("lab-order-list")).data["count"], 0)
        self.client.force_authenticate(user=self.patient_user)
        self.assertEqual(self.client.get(reverse("lab-order-list")).data["count"], 2)

    def test_status_workflow_and_report_access(self):
        self.assertEqual(self.create_orders().status_code, status.HTTP_201_CREATED)
        order = self.consultation.lab_orders.first()
        self.client.force_authenticate(user=self.lab_user)
        status_url = reverse("lab-order-status", args=[order.pk])
        self.assertEqual(
            self.client.patch(status_url, {"status": "Completed"}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.patch(status_url, {"status": "In Progress"}, format="json").status_code,
            status.HTTP_200_OK,
        )
        report_response = self.client.post(
            reverse("lab-order-report-upload", args=[order.pk]),
            {"report": self.pdf()},
            format="multipart",
        )
        self.assertEqual(report_response.status_code, status.HTTP_200_OK)
        with self.captureOnCommitCallbacks(execute=True):
            completed = self.client.patch(
                status_url,
                {"status": "Completed"},
                format="json",
            )
        self.assertEqual(completed.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(LabOrder.objects.get(pk=order.pk).completed_at)
        notification = Notification.objects.get(related_lab_order=order)
        self.assertEqual(notification.recipient, self.patient_user)
        self.assertEqual(
            notification.notification_type,
            Notification.Type.LAB_REPORT_READY,
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.patient_user.email])
        duplicate = notify_lab_report_ready(lab_order=order)
        self.assertEqual(duplicate.pk, notification.pk)
        self.assertEqual(Notification.objects.filter(related_lab_order=order).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        reopened = self.client.patch(status_url, {"status": "Pending"}, format="json")
        self.assertEqual(reopened.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(user=self.patient_user)
        download = self.client.get(reverse("lab-order-report-upload", args=[order.pk]))
        self.assertEqual(download.status_code, status.HTTP_200_OK)
        self.assertEqual(download["Content-Type"], "application/pdf")
        replacement = self.client.post(
            reverse("lab-order-report-upload", args=[order.pk]),
            {"report": self.pdf()},
            format="multipart",
        )
        self.assertEqual(replacement.status_code, status.HTTP_403_FORBIDDEN)

    def test_report_validation_and_missing_report(self):
        self.assertEqual(self.create_orders().status_code, status.HTTP_201_CREATED)
        order = self.consultation.lab_orders.first()
        self.client.force_authenticate(user=self.lab_user)
        url = reverse("lab-order-report-upload", args=[order.pk])
        invalid = self.client.post(url, {"report": self.pdf("report.txt")}, format="multipart")
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)
        oversized = self.pdf(content=b"%PDF-1.7\n" + b"x" * (5 * 1024 * 1024) + b"\n%%EOF")
        too_large = self.client.post(url, {"report": oversized}, format="multipart")
        self.assertEqual(too_large.status_code, status.HTTP_400_BAD_REQUEST)
        missing = self.client.get(reverse("lab-order-report-upload", args=[order.pk]))
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)
