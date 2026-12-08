from datetime import date, time, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from appointments.models import Appointment
from doctors.models import Doctor
from patients.models import PatientProfile

from .models import DoctorReview


@override_settings(DEBUG=False, PATIENT_API_TEST_MODE=False)
class DoctorReviewAPITests(APITestCase):

    def setUp(self):
        self.patient_role = Role.objects.create(name="Review patient")
        self.patient_user = User.objects.create_user(
            email="review-patient@example.com",
            password="Secure-Review-Pass!2026",
            first_name="Review",
            last_name="Patient",
            role=self.patient_role,
        )
        self.patient = PatientProfile.objects.create(
            user=self.patient_user,
            dob=date(1990, 1, 1),
            gender=PatientProfile.Gender.OTHER,
            address="Test address",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )
        self.doctor_role = Role.objects.create(name="Review doctor")
        self.doctor_user = User.objects.create_user(
            email="review-doctor@example.com",
            password="Secure-Doctor-Pass!2026",
            first_name="Review",
            last_name="Doctor",
            role=self.doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="500.00",
        )
        self.booked_by = self.patient_user
        self.appointment = self.make_appointment()
        self.client.force_authenticate(user=self.patient_user)

    def make_appointment(
        self,
        status_value=Appointment.Status.COMPLETED,
        start_time=time(9, 0),
        end_time=time(9, 30),
    ):
        return Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            date=timezone.localdate() - timedelta(days=1),
            start_time=start_time,
            end_time=end_time,
            token_number=Appointment.objects.filter(
                doctor=self.doctor,
                date=timezone.localdate() - timedelta(days=1),
            ).count() + 1,
            reason="Consultation",
            status=status_value,
            booked_by=self.booked_by,
        )

    def test_completed_appointment_can_be_reviewed_once(self):
        response = self.client.post(
            reverse("appointment-review", args=[self.appointment.pk]),
            {"rating": 5, "comment": "Excellent care."},
            format="json",
        )
        duplicate = self.client.post(
            reverse("appointment-review", args=[self.appointment.pk]),
            {"rating": 4, "comment": "Second review."},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(DoctorReview.objects.count(), 1)
        self.assertNotIn("patient", response.data)
        self.assertNotIn("patient_id", response.data)

    def test_review_requires_completed_appointment_and_owner(self):
        incomplete = self.make_appointment(
            Appointment.Status.BOOKED,
            start_time=time(9, 30),
            end_time=time(10, 0),
        )
        response = self.client.post(
            reverse("appointment-review", args=[incomplete.pk]),
            {"rating": 4},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        other_role = Role.objects.create(name="Other patient")
        other_user = User.objects.create_user(
            email="other-reviewer@example.com",
            password="Secure-Other-Pass!2026",
            first_name="Other",
            last_name="Patient",
            role=other_role,
        )
        self.client.force_authenticate(user=other_user)
        response = self.client.post(
            reverse("appointment-review", args=[self.appointment.pk]),
            {"rating": 4},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_ratings_are_rejected(self):
        response = self.client.post(
            reverse("appointment-review", args=[self.appointment.pk]),
            {"rating": 6},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_doctor_reviews_and_aggregated_rating(self):
        DoctorReview.objects.create(
            appointment=self.appointment,
            rating=4,
            comment="Good consultation.",
        )
        permission, _ = Permission.objects.get_or_create(
            module="doctors",
            action="view",
        )
        view_all, _ = Permission.objects.get_or_create(
            module="doctors",
            action="view_all",
        )
        role = Role.objects.create(name="Review admin")
        role.permissions.add(permission, view_all)
        user = User.objects.create_user(
            email="review-admin@example.com",
            password="Secure-Admin-Pass!2026",
            first_name="Review",
            last_name="Admin",
            role=role,
        )
        self.client.force_authenticate(user=user)

        reviews = self.client.get(
            reverse("doctor-review-list", args=[self.doctor.pk])
        )
        doctors = self.client.get(reverse("doctor-list-create"))

        self.assertEqual(reviews.status_code, status.HTTP_200_OK)
        self.assertNotIn("patient", reviews.data["results"][0])
        self.assertEqual(doctors.status_code, status.HTTP_200_OK)
        doctor_data = doctors.data["results"][0]
        self.assertEqual(doctor_data["average_rating"], 4.0)
        self.assertEqual(doctor_data["review_count"], 1)
