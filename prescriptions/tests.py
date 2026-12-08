from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status
from django.urls import reverse

from datetime import timedelta
from unittest.mock import patch

import requests
from django.test import TestCase, override_settings
from django.utils import timezone
from accounts.models import Permission, Role
from django.test import SimpleTestCase

from .serializers import (
    PrescriptionInputSerializer,
    PrescriptionItemInputSerializer,
)

from .models import DrugInfoCache
from .services.openfda_service import (
    lookup_drug,
    DrugBadRequestError,
    DrugNotFoundError,
    DrugServiceUnavailableError,
)


class DrugLookupTests(TestCase):

    # Test successful external API response
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_successful_lookup(self, mock_get):

        mock_get.return_value.status_code = 200

        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "openfda": {
                        "brand_name": ["Test Aspirin"],
                        "generic_name": ["Aspirin"]
                    }
                }
            ]
        }

        data = lookup_drug("aspirin")

        self.assertEqual(data["drug_name"], "aspirin")

        self.assertTrue(
            DrugInfoCache.objects.filter(
                drug_name="aspirin"
            ).exists()
        )

        mock_get.assert_called_once()


    # Test valid cache without external API call
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_cache_reuse(self, mock_get):

        DrugInfoCache.objects.create(
            drug_name="aspirin",
            data={"drug_name": "aspirin"}
        )

        data = lookup_drug(" ASPIRIN ")

        self.assertEqual(data["drug_name"], "aspirin")

        mock_get.assert_not_called()

        self.assertEqual(
            DrugInfoCache.objects.count(),
            1
        )


    # Test expired cache after 24 hours
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_expired_cache(self, mock_get):

        cache = DrugInfoCache.objects.create(
            drug_name="aspirin",
            data={"old_data": True}
        )

        DrugInfoCache.objects.filter(
            id=cache.id
        ).update(
            fetched_at=timezone.now() - timedelta(hours=25)
        )

        mock_get.return_value.status_code = 200

        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "openfda": {
                        "generic_name": ["Aspirin"]
                    }
                }
            ]
        }

        data = lookup_drug("aspirin")

        cache.refresh_from_db()

        mock_get.assert_called_once()

        self.assertEqual(cache.data, data)

        self.assertNotIn("old_data", cache.data)

        self.assertEqual(
            DrugInfoCache.objects.count(),
            1
        )

        self.assertGreater(
            cache.fetched_at,
            timezone.now() - timedelta(hours=24)
        )


    # Test drug not found
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_drug_not_found(self, mock_get):

        mock_get.return_value.status_code = 404

        with self.assertRaises(DrugNotFoundError):

            lookup_drug("unknownmedicine")

        self.assertEqual(
            DrugInfoCache.objects.count(),
            0
        )


    # Test external API timeout
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_api_timeout(self, mock_get):

        mock_get.side_effect = requests.Timeout()

        with self.assertRaises(DrugServiceUnavailableError):

            lookup_drug("aspirin")

        self.assertEqual(
            DrugInfoCache.objects.count(),
            0
        )


    # Test empty drug name
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_empty_drug_name(self, mock_get):

        with self.assertRaises(DrugBadRequestError):

            lookup_drug("   ")

        mock_get.assert_not_called()


    # Test invalid external JSON response
    @patch("prescriptions.services.openfda_service.requests.get")
    def test_invalid_api_response(self, mock_get):

        mock_get.return_value.status_code = 200

        mock_get.return_value.json.side_effect = ValueError(
            "Invalid JSON"
        )

        with self.assertRaises(DrugServiceUnavailableError):

            lookup_drug("aspirin")

    @patch("prescriptions.services.openfda_service.requests.get")
    def test_bad_request_response(self, mock_get):
        mock_get.return_value.status_code = 400

        with self.assertRaises(DrugBadRequestError):
            lookup_drug("aspirin")

    @patch("prescriptions.services.openfda_service.requests.get")
    def test_missing_optional_openfda_fields(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "openfda": {
                        "brand_name": ["Test Aspirin"],
                    },
                }
            ]
        }

        data = lookup_drug("aspirin")

        self.assertEqual(data["brand_name"], ["Test Aspirin"])
        self.assertEqual(data["generic_name"], [])
        self.assertEqual(data["manufacturer"], [])
        self.assertEqual(data["warnings"], [])


# Test drug lookup REST API
@override_settings(CLINICAL_DEV_MODE=False)
class DrugLookupAPITests(APITestCase):

    def setUp(self):

        # Create a temporary test user
        User = get_user_model()

        self.user = User.objects.create_user(
            email="doctor@example.com",
            password="TestPassword123!",
            first_name="Test",
            last_name="Doctor"
        )
        permission = Permission.objects.create(
            module="prescriptions",
            action="view",
        )
        role = Role.objects.create(name="Prescriber")
        role.permissions.add(permission)
        self.user.role = role
        self.user.save(update_fields=["role"])

        # Authenticate the test user
        self.client.force_authenticate(
            user=self.user
        )

        self.url = reverse("drug-lookup")


    # Test successful drug lookup
    @patch("prescriptions.views.lookup_drug")
    def test_lookup_success(self, mock_lookup):

        mock_lookup.return_value = {
            "drug_name": "aspirin",
            "source": "openFDA"
        }

        response = self.client.get(
            self.url,
            {"name": "aspirin"}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data["drug_name"],
            "aspirin"
        )

        mock_lookup.assert_called_once_with(
            "aspirin"
        )


    # Test missing drug name
    @patch("prescriptions.views.lookup_drug")
    def test_missing_drug_name(self, mock_lookup):

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        mock_lookup.assert_not_called()


    # Test drug not found
    @patch("prescriptions.views.lookup_drug")
    def test_drug_not_found(self, mock_lookup):

        mock_lookup.side_effect = DrugNotFoundError(
            "Drug information not found"
        )

        response = self.client.get(
            self.url,
            {"name": "unknownmedicine"}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND
        )

    @patch("prescriptions.views.lookup_drug")
    def test_bad_request_from_external_service(self, mock_lookup):
        mock_lookup.side_effect = DrugBadRequestError(
            "Invalid drug name or API query"
        )

        response = self.client.get(
            self.url,
            {"name": "aspirin"},
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )


    # Test external service unavailable
    @patch("prescriptions.views.lookup_drug")
    def test_service_unavailable(self, mock_lookup):

        mock_lookup.side_effect = (
            DrugServiceUnavailableError(
                "Drug information service is unavailable"
            )
        )

        response = self.client.get(
            self.url,
            {"name": "aspirin"}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE
        )


    # Test unauthenticated access
    @patch("prescriptions.views.lookup_drug")
    def test_unauthenticated(self, mock_lookup):

        self.client.force_authenticate(user=None)

        response = self.client.get(
            self.url,
            {"name": "aspirin"}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED
        )

        mock_lookup.assert_not_called()


    @override_settings(
        DEBUG=True,
        LOCAL_API_TEST_MODE_ENABLED=True,
        CLINICAL_DEV_MODE=True,
    )
    @patch("prescriptions.views.lookup_drug", return_value={"drug_name": "aspirin"})
    def test_development_lookup_without_authentication(self, mock_lookup):
        self.client.force_authenticate(user=None)
        for headers in ({}, {"HTTP_AUTHORIZATION": "Bearer invalid-token"}):
            with self.subTest(headers=headers):
                response = self.client.get(self.url, {"name": "aspirin"}, **headers)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.data["drug_name"], "aspirin")
        self.assertEqual(mock_lookup.call_count, 2)

    @override_settings(
        DEBUG=False,
        LOCAL_API_TEST_MODE_ENABLED=True,
        CLINICAL_DEV_MODE=True,
    )
    @patch("prescriptions.views.lookup_drug")
    def test_development_lookup_requires_debug(self, mock_lookup):
        self.client.force_authenticate(user=None)
        response = self.client.get(self.url, {"name": "aspirin"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        mock_lookup.assert_not_called()

    # Test drug name normalization
    @patch("prescriptions.views.lookup_drug")
    def test_normalized_drug_name(self, mock_lookup):

        mock_lookup.return_value = {
            "drug_name": "aspirin"
        }

        response = self.client.get(
            self.url,
            {"name": " ASPIRIN "}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        mock_lookup.assert_called_once_with(
            "aspirin"
        )


class PrescriptionInputValidationTests(SimpleTestCase):

    def setUp(self):
        self.valid_item = {
            "drug_name": "Aspirin",
            "dosage": "100mg",
            "frequency": "Once daily",
            "duration_days": 7,
        }

    def test_valid_single_medicine(self):
        serializer = PrescriptionInputSerializer(data={"medicines": [self.valid_item]})
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_valid_multiple_medicines(self):
        second = {
            "drug_name": "Metformin",
            "dosage": "500mg",
            "frequency": "Twice daily",
            "duration_days": 30,
            "instructions": "Take after meals",
        }
        serializer = PrescriptionInputSerializer(
            data={"medicines": [self.valid_item, second]}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_empty_medicine_list_rejected(self):
        serializer = PrescriptionInputSerializer(data={"medicines": []})
        self.assertFalse(serializer.is_valid())
        self.assertIn("medicines", serializer.errors)

    def test_missing_medicines_rejected(self):
        serializer = PrescriptionInputSerializer(data={})
        self.assertFalse(serializer.is_valid())
        self.assertIn("medicines", serializer.errors)

    def test_missing_required_item_field_rejected(self):
        for field in ("drug_name", "dosage", "frequency", "duration_days"):
            with self.subTest(field=field):
                item = self.valid_item.copy()
                item.pop(field)
                serializer = PrescriptionItemInputSerializer(data=item)
                self.assertFalse(serializer.is_valid())
                self.assertIn(field, serializer.errors)

    def test_blank_required_item_fields_rejected(self):
        for field in ("drug_name", "dosage", "frequency"):
            with self.subTest(field=field):
                item = self.valid_item.copy()
                item[field] = "   "
                serializer = PrescriptionItemInputSerializer(data=item)
                self.assertFalse(serializer.is_valid())
                self.assertIn(field, serializer.errors)

    def test_duration_must_be_positive(self):
        for duration in (0, -1):
            with self.subTest(duration=duration):
                item = self.valid_item.copy()
                item["duration_days"] = duration
                serializer = PrescriptionItemInputSerializer(data=item)
                self.assertFalse(serializer.is_valid())
                self.assertIn("duration_days", serializer.errors)

    def test_optional_instructions_defaults_empty(self):
        serializer = PrescriptionItemInputSerializer(data=self.valid_item)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["instructions"], "")
