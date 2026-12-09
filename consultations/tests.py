from datetime import timedelta
from django.test import SimpleTestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from accounts.models import Permission, Role
from appointments.models import Appointment
from doctors.models import Doctor
from patients.models import PatientProfile
from django.utils import timezone
from .models import Consultation
from .serializers import ConsultationInputSerializer


class ConsultationInputTests(SimpleTestCase):

    # Common valid input
    def setUp(self):

        self.data = {
            "symptoms": "Fever and headache",
            "diagnosis": "Viral infection",
            "notes": "Patient advised to rest",
            "follow_up_date": timezone.localdate() + timedelta(days=7)
        }

    # Test valid consultation
    def test_valid_consultation(self):

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())


    # Test missing symptoms
    def test_missing_symptoms(self):

        self.data.pop("symptoms")

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("symptoms", serializer.errors)


    # Test empty symptoms
    def test_empty_symptoms(self):

        self.data["symptoms"] = ""

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("symptoms", serializer.errors)


    # Test whitespace-only symptoms
    def test_whitespace_symptoms(self):

        self.data["symptoms"] = "   "

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("symptoms", serializer.errors)


    # Test missing diagnosis
    def test_missing_diagnosis(self):

        self.data.pop("diagnosis")

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("diagnosis", serializer.errors)


    # Test empty diagnosis
    def test_empty_diagnosis(self):

        self.data["diagnosis"] = ""

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("diagnosis", serializer.errors)


    # Test past follow-up date
    def test_past_follow_up_date(self):

        self.data["follow_up_date"] = (
            timezone.localdate() - timedelta(days=1)
        )

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("follow_up_date", serializer.errors)


    # Test future follow-up date
    def test_future_follow_up_date(self):

        self.data["follow_up_date"] = (
            timezone.localdate() + timedelta(days=10)
        )

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())


    # Test today's follow-up date
    def test_today_follow_up_date(self):

        self.data["follow_up_date"] = timezone.localdate()

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())


    # Test invalid date format
    def test_invalid_date_format(self):

        self.data["follow_up_date"] = "invalid-date"

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("follow_up_date", serializer.errors)


    # Test optional fields
    def test_optional_fields(self):

        self.data.pop("notes")
        self.data.pop("follow_up_date")

        serializer = ConsultationInputSerializer(data=self.data)

        self.assertTrue(serializer.is_valid())

        self.assertEqual(
            serializer.validated_data["notes"], ""
        )

        self.assertIsNone(
            serializer.validated_data["follow_up_date"]
        )

    # Test null follow-up date
    def test_null_follow_up_date(self):
        self.data["follow_up_date"] = None
        serializer = ConsultationInputSerializer(data=self.data)
        self.assertTrue(serializer.is_valid())
        self.assertIsNone(serializer.validated_data["follow_up_date"])


class ConsultationWorkflowTests(APITestCase):
    def setUp(self):
        doctor_role = Role.objects.create(name="Doctor", is_active=True)
        for action in ("create", "view", "update", "complete", "history_view"):
            permission, _ = Permission.objects.get_or_create(module="consultations", action=action)
            doctor_role.permissions.add(permission)
        self.doctor = get_user_model().objects.create_user(
            email="consultation-doctor@example.test",
            password="TestPassword123!",
            first_name="Consultation",
            last_name="Doctor",
            role=doctor_role,
        )
        self.doctor_profile = Doctor.objects.create(
            user=self.doctor,
            specialization="General Medicine",
            qualification="MBBS",
            consultation_fee=500,
        )
        patient_role = Role.objects.create(name="Patient", is_active=True)
        patient_role.permissions.add(*Permission.objects.filter(module="consultations", action__in=["view", "history_view"]))
        patient_user = get_user_model().objects.create_user(
            email="consultation-patient@example.test",
            password="TestPassword123!",
            first_name="Consultation",
            last_name="Patient",
            role=patient_role,
        )
        self.patient_user = patient_user
        self.patient = PatientProfile.objects.create(
            user=patient_user,
            dob="1990-01-01",
            gender=PatientProfile.Gender.OTHER,
            address="Address",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876500000",
        )
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor_profile,
            date=timezone.localdate(),
            start_time="09:00",
            end_time="09:30",
            token_number=1,
            reason="Consultation",
            status=Appointment.Status.CHECKED_IN,
            booked_by=self.doctor,
        )

    def grant(self, user, action):
        permission = Permission.objects.create(module="consultations", action=action)
        user.role.permissions.add(permission)

    def test_doctor_creates_and_completes_consultation(self):
        self.client.force_authenticate(user=self.doctor)
        response = self.client.post(
            reverse("consultation-create", args=[self.appointment.pk]),
            {"symptoms": "Cough", "diagnosis": "Viral infection"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        consultation_id = response.data["id"]
        self.assertEqual(response.data["patient"]["id"], self.patient.user_id)
        self.assertEqual(
            self.client.post(reverse("consultation-complete", args=[consultation_id])).status_code,
            status.HTTP_200_OK,
        )
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.COMPLETED)

    def test_duplicate_consultation_is_rejected(self):
        self.client.force_authenticate(user=self.doctor)
        payload = {"symptoms": "Cough", "diagnosis": "Viral infection"}
        url = reverse("consultation-create", args=[self.appointment.pk])
        self.assertEqual(self.client.post(url, payload, format="json").status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, status.HTTP_400_BAD_REQUEST)

    def test_patient_history_route_returns_appointment_and_consultation(self):
        consultation = Consultation.objects.create(
            appointment=self.appointment,
            symptoms="Cough",
            diagnosis="Viral infection",
        )
        self.client.force_authenticate(user=self.patient_user)
        response = self.client.get(
            reverse("patient-history", args=[self.patient.pk]),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(
            {event["type"] for event in response.data["results"]},
            {"appointment", "consultation"},
        )
