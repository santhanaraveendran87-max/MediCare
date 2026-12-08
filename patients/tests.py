from datetime import date

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from .models import PatientProfile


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
