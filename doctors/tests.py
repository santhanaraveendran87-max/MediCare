from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from .models import Doctor, DoctorSchedule, DoctorLeave


# Enable token-free testing
@override_settings(DEBUG=True, CLINICAL_DEV_MODE=True)
class DoctorManagementTests(APITestCase):

    # Create test data
    def setUp(self):

        User = get_user_model()

        self.user = User.objects.create_user(
            email="testdoctor@example.com",
            password="TestPassword123!",
            first_name="Arun",
            last_name="Kumar"
        )

        self.doctor = Doctor.objects.create(
            user=self.user,
            specialization="Cardiology",
            qualification="MBBS, MD",
            experience_years=8,
            consultation_fee=500,
            is_available=True
        )

        self.schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=0,
            start_time="09:00:00",
            end_time="13:00:00",
            slot_duration=30,
            is_active=True
        )

        self.future_date = (
            timezone.localdate() + timedelta(days=5)
        )

        self.leave = DoctorLeave.objects.create(
            doctor=self.doctor,
            leave_date=self.future_date,
            reason="Personal leave"
        )

        self.doctor_url = reverse(
            "doctor-list-create"
        )

        self.schedule_url = reverse(
            "doctor-schedule-list-create"
        )

        self.leave_url = reverse(
            "doctor-leave-list-create"
        )

    # -----------------------------------
    # DOCTOR PROFILE TESTS
    # -----------------------------------

    # Test doctor listing
    def test_doctor_list(self):

        response = self.client.get(self.doctor_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(response.data["count"], 1)

    # Test doctor profile details
    def test_doctor_detail(self):

        url = reverse(
            "doctor-detail",
            args=[self.doctor.id]
        )

        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data["specialization"],
            "Cardiology"
        )

    # Test doctor searching
    def test_doctor_search(self):

        response = self.client.get(
            self.doctor_url,
            {"search": "Arun"}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(response.data["count"], 1)

    # Test doctor filtering
    def test_doctor_filter(self):

        response = self.client.get(
            self.doctor_url,
            {"specialization": "Cardiology"}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(response.data["count"], 1)

    # Test invalid consultation fee
    def test_negative_consultation_fee(self):

        url = reverse(
            "doctor-detail",
            args=[self.doctor.id]
        )

        response = self.client.patch(
            url,
            {"consultation_fee": -500},
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # -----------------------------------
    # DOCTOR SCHEDULE TESTS
    # -----------------------------------

    # Test schedule creation
    def test_create_schedule(self):

        data = {
            "doctor": self.doctor.id,
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "13:00:00",
            "slot_duration": 30,
            "is_active": True
        }

        response = self.client.post(
            self.schedule_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            DoctorSchedule.objects.count(),
            2
        )

    # Test schedule listing
    def test_schedule_list(self):

        response = self.client.get(
            self.schedule_url
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(response.data["count"], 1)

    # Test invalid working hours
    def test_invalid_schedule_time(self):

        data = {
            "doctor": self.doctor.id,
            "day_of_week": 1,
            "start_time": "15:00:00",
            "end_time": "09:00:00",
            "slot_duration": 30
        }

        response = self.client.post(
            self.schedule_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test zero slot duration
    def test_zero_slot_duration(self):

        data = {
            "doctor": self.doctor.id,
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "13:00:00",
            "slot_duration": 0
        }

        response = self.client.post(
            self.schedule_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test excessive slot duration
    def test_excessive_slot_duration(self):

        data = {
            "doctor": self.doctor.id,
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "10:00:00",
            "slot_duration": 120
        }

        response = self.client.post(
            self.schedule_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test duplicate weekly schedule
    def test_duplicate_schedule(self):

        data = {
            "doctor": self.doctor.id,
            "day_of_week": 0,
            "start_time": "09:00:00",
            "end_time": "13:00:00",
            "slot_duration": 30
        }

        response = self.client.post(
            self.schedule_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test invalid weekday
    def test_invalid_weekday(self):

        data = {
            "doctor": self.doctor.id,
            "day_of_week": 7,
            "start_time": "09:00:00",
            "end_time": "13:00:00",
            "slot_duration": 30
        }

        response = self.client.post(
            self.schedule_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test schedule update
    def test_update_schedule(self):

        url = reverse(
            "doctor-schedule-detail",
            args=[self.schedule.id]
        )

        response = self.client.patch(
            url,
            {"slot_duration": 15},
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.schedule.refresh_from_db()

        self.assertEqual(
            self.schedule.slot_duration,
            15
        )

    # Test schedule deletion
    def test_delete_schedule(self):

        url = reverse(
            "doctor-schedule-detail",
            args=[self.schedule.id]
        )

        response = self.client.delete(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT
        )

        self.assertFalse(
            DoctorSchedule.objects.filter(
                id=self.schedule.id
            ).exists()
        )

    # -----------------------------------
    # DOCTOR LEAVE TESTS
    # -----------------------------------

    # Test leave creation
    def test_create_leave(self):

        data = {
            "doctor": self.doctor.id,
            "leave_date": str(
                timezone.localdate() + timedelta(days=10)
            ),
            "reason": "Personal leave"
        }

        response = self.client.post(
            self.leave_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            DoctorLeave.objects.count(),
            2
        )

    # Test leave listing
    def test_leave_list(self):

        response = self.client.get(self.leave_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(response.data["count"], 1)

    # Test past leave date
    def test_past_leave_date(self):

        data = {
            "doctor": self.doctor.id,
            "leave_date": str(
                timezone.localdate() - timedelta(days=1)
            ),
            "reason": "Past leave"
        }

        response = self.client.post(
            self.leave_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test duplicate leave date
    def test_duplicate_leave(self):

        data = {
            "doctor": self.doctor.id,
            "leave_date": str(self.future_date),
            "reason": "Duplicate leave"
        }

        response = self.client.post(
            self.leave_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test invalid doctor ID
    def test_invalid_doctor_leave(self):

        data = {
            "doctor": 999999,
            "leave_date": str(self.future_date),
            "reason": "Invalid doctor"
        }

        response = self.client.post(
            self.leave_url,
            data,
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    # Test leave deletion
    def test_delete_leave(self):

        url = reverse(
            "doctor-leave-detail",
            args=[self.leave.id]
        )

        response = self.client.delete(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT
        )

        self.assertFalse(
            DoctorLeave.objects.filter(
                id=self.leave.id
            ).exists()
        )