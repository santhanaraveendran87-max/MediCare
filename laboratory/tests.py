from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from accounts.models import Permission, Role

from rest_framework.test import APITestCase
from rest_framework import status

from .models import LabTest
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
