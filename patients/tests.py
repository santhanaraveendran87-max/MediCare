from datetime import date
from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from .models import PatientProfile
from .services.pincode_service import (
    InvalidPincode,
    PincodeNotFound,
    PincodeServiceUnavailable,
    lookup_pincode,
)


@override_settings(DEBUG=False, PATIENT_API_TEST_MODE=False)
class PatientAPIIntegrationTests(APITestCase):

    def setUp(self):
        self.patient_role = Role.objects.create(name="Patient")
        staff_role = Role.objects.create(name="Patient staff")
        staff_role.permissions.add(
            Permission.objects.create(module="patients", action="view"),
            Permission.objects.create(module="patients", action="create"),
            Permission.objects.create(module="patients", action="update"),
        )
        self.staff = User.objects.create_user(
            email="staff@example.com",
            password="Secure-Staff-Pass!2026",
            first_name="Clinic",
            last_name="Staff",
            role=staff_role,
        )
        self.client.force_authenticate(user=self.staff)

    def create_patient(self, email, first_name, city="Chennai"):
        user = User.objects.create_user(
            email=email,
            password="Secure-Patient-Pass!2026",
            first_name=first_name,
            last_name="Patient",
            phone="9876543210",
            role=self.patient_role,
        )
        return PatientProfile.objects.create(
            user=user,
            dob=date(1990, 1, 1),
            gender=PatientProfile.Gender.OTHER,
            blood_group=PatientProfile.BloodGroup.A_POSITIVE,
            address="Test address",
            pincode="600001",
            city=city,
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )

    def registration_data(self, **overrides):
        data = {
            "first_name": "Asha",
            "last_name": "Patient",
            "email": "asha@example.com",
            "password": "Secure-Registration-Pass!2026",
            "phone": "9876543210",
            "dob": "1990-01-01",
            "gender": "Female",
            "blood_group": "A+",
            "address": "Test address",
            "pincode": "600001",
            "city": "Chennai",
            "district": "Chennai",
            "state": "Tamil Nadu",
            "emergency_contact": "9876543211",
        }
        data.update(overrides)
        return data

    def test_registration_creates_user_and_patient_profile(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            reverse("patient-register"),
            self.registration_data(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email="asha@example.com")
        self.assertTrue(user.check_password("Secure-Registration-Pass!2026"))
        self.assertEqual(user.role, self.patient_role)
        self.assertTrue(
            PatientProfile.objects.filter(user=user).exists()
        )

    def test_registration_rejects_invalid_pincode(self):
        response = self.client.post(
            reverse("patient-register"),
            self.registration_data(pincode="012345"),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("pincode", response.data)
        self.assertFalse(User.objects.filter(email="asha@example.com").exists())

    def test_listing_supports_search_filter_ordering_and_pagination(self):
        self.create_patient("alice.one@example.com", "Alice One")
        self.create_patient("alice.two@example.com", "Alice Two")
        self.create_patient("bob@example.com", "Bob", city="Madurai")

        response = self.client.get(
            reverse("patient-create"),
            {
                "search": "Alice",
                "city": "chennai",
                "ordering": "-user__first_name",
                "page_size": 1,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["first_name"], "Alice Two")
        self.assertIsNotNone(response.data["next"])

    def test_detail_retrieval_and_profile_update(self):
        patient = self.create_patient("patient@example.com", "Original")
        detail_url = reverse("patient-detail", args=[patient.pk])

        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "patient@example.com")

        response = self.client.patch(
            detail_url,
            {"first_name": "Updated", "city": "Coimbatore"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient.refresh_from_db()
        patient.user.refresh_from_db()
        self.assertEqual(patient.user.first_name, "Updated")
        self.assertEqual(patient.city, "Coimbatore")

    def test_patient_listing_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(reverse("patient-create"))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_patient_can_only_list_and_retrieve_their_own_profile(self):
        own_patient = self.create_patient(
            "self@example.com",
            "Self",
        )
        other_patient = self.create_patient(
            "other@example.com",
            "Other",
        )
        self.client.force_authenticate(user=own_patient.user)

        list_response = self.client.get(reverse("patient-create"))
        detail_response = self.client.get(
            reverse("patient-detail", args=[other_patient.pk])
        )

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["count"], 1)
        self.assertEqual(
            list_response.data["results"][0]["id"],
            own_patient.pk,
        )
        self.assertEqual(detail_response.status_code, status.HTTP_404_NOT_FOUND)


@override_settings(
    PINCODE_API_BASE_URL="https://example.test/pincode",
    PINCODE_API_TIMEOUT=5,
    PINCODE_CACHE_TIMEOUT=86400,
)
class PincodeLookupServiceTests(SimpleTestCase):

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @staticmethod
    def response(post_offices):
        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return [{
                    "Status": "Success",
                    "PostOffice": post_offices,
                }]

        return FakeResponse()

    def office(self, **overrides):
        office = {
            "Name": "Kottayam",
            "BranchType": "Head Post Office",
            "DeliveryStatus": "Delivery",
            "Division": "Kottayam",
            "District": "Kottayam",
            "Region": "Kochi",
            "State": "Kerala",
            "Country": "India",
            "Pincode": "686001",
        }
        office.update(overrides)
        return office

    @patch("patients.services.pincode_service.requests.get")
    def test_successful_lookup_maps_actual_offices_and_caches(self, mock_get):
        mock_get.return_value = self.response([self.office()])

        result = lookup_pincode("686001")
        repeated_result = lookup_pincode("686001")

        self.assertEqual(result["city"], None)
        self.assertEqual(result["district"], "Kottayam")
        self.assertEqual(result["state"], "Kerala")
        self.assertEqual(result["post_offices"][0]["name"], "Kottayam")
        self.assertEqual(
            result["post_offices"][0]["delivery_status"],
            "Delivery",
        )
        self.assertEqual(repeated_result, result)
        mock_get.assert_called_once_with(
            "https://example.test/pincode/686001",
            timeout=5,
        )

    @patch("patients.services.pincode_service.requests.get")
    def test_invalid_pincode_does_not_call_external_service(self, mock_get):
        with self.assertRaises(InvalidPincode):
            lookup_pincode("012345")
        mock_get.assert_not_called()

    @patch("patients.services.pincode_service.requests.get")
    def test_nonexistent_pincode_is_not_cached(self, mock_get):
        mock_get.return_value = type(
            "FakeResponse",
            (),
            {
                "raise_for_status": lambda self: None,
                "json": lambda self: [{
                    "Status": "Error",
                    "PostOffice": None,
                }],
            },
        )()

        with self.assertRaises(PincodeNotFound):
            lookup_pincode("999999")
        mock_get.assert_called_once()

    @patch("patients.services.pincode_service.requests.get")
    def test_timeout_and_malformed_response_are_service_errors(self, mock_get):
        mock_get.side_effect = requests.Timeout()
        with self.assertRaises(PincodeServiceUnavailable):
            lookup_pincode("686001")

        mock_get.side_effect = None
        mock_get.return_value = type(
            "FakeResponse",
            (),
            {
                "raise_for_status": lambda self: None,
                "json": lambda self: {"unexpected": True},
            },
        )()
        with self.assertRaises(PincodeServiceUnavailable):
            lookup_pincode("686002")


@override_settings(DEBUG=False)
class PincodeLookupAPITests(APITestCase):

    def setUp(self):
        role = Role.objects.create(name="Pincode user")
        user = User.objects.create_user(
            email="pincode-user@example.com",
            password="Secure-Pincode-Pass!2026",
            first_name="Pincode",
            last_name="User",
            role=role,
        )
        self.client.force_authenticate(user=user)

    @patch("patients.views.lookup_pincode")
    def test_lookup_endpoint_returns_data(self, mock_lookup):
        mock_lookup.return_value = {
            "pincode": "686001",
            "city": None,
            "district": "Kottayam",
            "state": "Kerala",
            "country": "India",
            "post_offices": [],
        }

        response = self.client.get(reverse("pincode-lookup", args=["686001"]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["district"], "Kottayam")

    @patch(
        "patients.views.lookup_pincode",
        side_effect=PincodeServiceUnavailable,
    )
    def test_lookup_endpoint_reports_service_unavailable(self, _):
        response = self.client.get(reverse("pincode-lookup", args=["686001"]))

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )


@override_settings(
    DEBUG=True,
    LOCAL_API_TEST_MODE_ENABLED=True,
    PATIENT_API_TEST_MODE=True,
)
class PatientAPITestModeTests(APITestCase):

    def setUp(self):
        role = Role.objects.create(name="Patient")
        user = User.objects.create_user(
            email="test-mode-patient@example.com",
            password="Secure-Test-Mode-Pass!2026",
            first_name="Test",
            last_name="Patient",
            role=role,
        )
        self.patient = PatientProfile.objects.create(
            user=user,
            dob=date(1990, 1, 1),
            gender=PatientProfile.Gender.OTHER,
            address="Test address",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )

    def test_patient_list_and_detail_work_without_token_in_test_mode(self):
        list_response = self.client.get(reverse("patient-create"))
        detail_response = self.client.get(
            reverse("patient-detail", args=[self.patient.pk])
        )

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["count"], 1)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)

    def test_staff_patient_create_route_works_without_token_in_test_mode(self):
        response = self.client.post(
            reverse("patient-create"),
            {
                "first_name": "New",
                "last_name": "Patient",
                "email": "new-test-patient@example.com",
                "password": "River!Lamp#9042",
                "phone": "9876543212",
                "dob": "1992-03-04",
                "gender": "Female",
                "blood_group": "O+",
                "address": "Test address",
                "pincode": "600001",
                "city": "Chennai",
                "district": "Chennai",
                "state": "Tamil Nadu",
                "emergency_contact": "9876543213",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_pincode_lookup_works_without_token_in_test_mode(self):
        with patch("patients.views.lookup_pincode") as mock_lookup:
            mock_lookup.return_value = {
                "pincode": "600001",
                "city": "Chennai",
                "district": "Chennai",
                "state": "Tamil Nadu",
                "country": "India",
                "post_offices": [],
            }
            response = self.client.get(
                reverse("pincode-lookup", args=["600001"])
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
