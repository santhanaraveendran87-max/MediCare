from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from django.urls import reverse
from accounts.models import Permission, Role
from departments.models import Department

from rest_framework import status
from rest_framework.test import APITestCase

from .models import Doctor, DoctorSchedule, DoctorLeave
from .services import (
    get_available_slots,
    is_doctor_available,
    is_doctor_on_leave,
)


# Enable token-free testing
@override_settings(
    DEBUG=True,
    LOCAL_API_TEST_MODE_ENABLED=True,
    CLINICAL_DEV_MODE=True,
)
class DoctorManagementTests(APITestCase):

    # Create test data
    def setUp(self):

        User = get_user_model()
        doctor_role = Role.objects.create(name="Doctor", is_active=True)

        self.user = User.objects.create_user(
            email="testdoctor@example.com",
            password="TestPassword123!",
            first_name="Arun",
            last_name="Kumar",
            role=doctor_role,
        )

        self.doctor = Doctor.objects.create(
            user=self.user,
            department=Department.objects.create(name="Doctor Test Department"),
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

    @override_settings(
        DEBUG=False,
        LOCAL_API_TEST_MODE_ENABLED=False,
        CLINICAL_DEV_MODE=False,
        DOCTOR_API_TEST_MODE=False,
    )
    def test_doctor_directory_and_detail_are_public(self):
        self.client.force_authenticate(user=None)
        listing = self.client.get(self.doctor_url)
        detail = self.client.get(
            reverse("doctor-detail", args=[self.doctor.pk]),
        )
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data["count"], 1)
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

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
        own_schedule = self.client.get(reverse("doctor-own-schedule"))
        self.assertEqual(own_schedule.status_code, status.HTTP_200_OK)
        self.assertEqual(own_schedule.data["count"], 1)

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

    def test_duplicate_doctor_profile_rejected(self):
        response = self.client.post(
            self.doctor_url,
            {
                "user": self.user.id,
                "specialization": "Neurology",
                "qualification": "MBBS",
                "experience_years": 5,
                "consultation_fee": "400.00",
                "is_available": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_availability_service_detects_leave(self):
        self.assertTrue(is_doctor_on_leave(self.doctor, self.future_date))
        self.assertFalse(is_doctor_available(self.doctor, self.future_date))

    def test_availability_service_returns_scheduled_slots(self):
        date = timezone.localdate() + timedelta(days=(
            7 - timezone.localdate().weekday()
        ))
        while date.weekday() != 0:
            date += timedelta(days=1)
        if date <= self.future_date:
            date += timedelta(days=7)
        slots = get_available_slots(self.doctor, date)
        self.assertGreater(len(slots), 0)

    def test_candidate_slots_respect_working_hours_and_slot_duration(self):
        date = timezone.localdate()
        while date.weekday() != 0:
            date += timedelta(days=1)
        slots = get_available_slots(self.doctor, date)
        if slots:
            self.schedule.refresh_from_db()
            self.assertGreaterEqual(slots[0], self.schedule.start_time)
            self.assertLessEqual(slots[-1], self.schedule.end_time)

    @override_settings(DEBUG=False, CLINICAL_DEV_MODE=False)
    def test_dynamic_permission_revocation_and_inactive_role(self):
        permission = Permission.objects.create(
            module="doctors",
            action="view_schedules",
        )
        role = self.user.role
        role.permissions.add(permission)
        self.user.is_active = True
        self.user.save()
        self.client.force_authenticate(user=self.user)

        response = self.client.get(self.schedule_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        role.permissions.clear()
        response = self.client.get(self.schedule_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        role.permissions.add(permission)
        role.is_active = False
        role.save()
        response = self.client.get(self.schedule_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(DEBUG=False, CLINICAL_DEV_MODE=False)
class DoctorScopedAuthorizationTests(APITestCase):

    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="TestPassword123!",
            first_name="Owner",
            last_name="Doctor",
        )
        self.other = User.objects.create_user(
            email="other@example.com",
            password="TestPassword123!",
            first_name="Other",
            last_name="Doctor",
        )
        self.owner_doctor = Doctor.objects.create(
            user=self.owner,
            department=Department.objects.create(name="Scoped Doctor Department"),
            specialization="Cardiology",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="500.00",
        )
        self.other_doctor = Doctor.objects.create(
            user=self.other,
            department=self.owner_doctor.department,
            specialization="Neurology",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="600.00",
        )
        role = Role.objects.create(name="ClinicalDoctor", is_active=True)
        for action in (
            "view",
            "update",
            "view_schedules",
            "manage_schedules",
            "view_leaves",
            "manage_leaves",
        ):
            permission = Permission.objects.create(
                module="doctors",
                action=action,
            )
            role.permissions.add(permission)
        self.owner.role = role
        self.owner.save(update_fields=["role"])
        self.client.force_authenticate(user=self.owner)

        self.other_schedule = DoctorSchedule.objects.create(
            doctor=self.other_doctor,
            day_of_week=1,
            start_time="09:00",
            end_time="13:00",
            slot_duration=30,
        )
        self.other_leave = DoctorLeave.objects.create(
            doctor=self.other_doctor,
            leave_date=timezone.localdate() + timedelta(days=10),
            reason="Private leave reason",
        )

    def test_owner_profile_list_is_scoped_to_owned_profile(self):
        response = self.client.get(reverse("doctor-list-create"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], self.owner_doctor.id)

    def test_cross_doctor_profile_detail_is_hidden(self):
        response = self.client.get(
            reverse("doctor-detail", args=[self.other_doctor.id])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_cannot_update_another_doctor_profile(self):
        response = self.client.patch(
            reverse("doctor-detail", args=[self.other_doctor.id]),
            {"consultation_fee": "1.00"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cross_doctor_schedule_is_hidden_and_cannot_be_updated(self):
        url = reverse("doctor-schedule-detail", args=[self.other_schedule.id])
        self.assertEqual(
            self.client.get(url).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(url, {"slot_duration": 15}, format="json").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_cross_doctor_leave_is_hidden_and_cannot_be_deleted(self):
        url = reverse("doctor-leave-detail", args=[self.other_leave.id])
        self.assertEqual(
            self.client.get(url).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.delete(url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_owner_dashboard_uses_owned_doctor(self):
        permission = Permission.objects.filter(
            module="doctors",
            action="view_dashboard",
        ).first()
        if permission is None:
            permission = Permission.objects.create(
                module="doctors",
                action="view_dashboard",
            )
        self.owner.role.permissions.add(permission)

        response = self.client.get(reverse("doctor-dashboard"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["doctor_id"], self.owner_doctor.id)
        self.assertEqual(
            response.data["doctor_name"],
            " ".join(
                part
                for part in (
                    self.owner_doctor.user.first_name,
                    self.owner_doctor.user.last_name,
                )
                if part
            ),
        )
        self.assertIn("today_appointments", response.data)
        self.assertIn("today_appointment_count", response.data)
        self.assertIn("weekly_completed_appointment_count", response.data)
        self.assertIn("average_rating", response.data)

    def test_missing_shared_statistics_are_reported_as_unavailable(self):
        permission = Permission.objects.create(
            module="doctors",
            action="view_dashboard",
        )
        self.owner.role.permissions.add(permission)

        get_model = apps.get_model

        def missing_shared_model(
            app_label,
            model_name=None,
            *args,
            **kwargs,
        ):
            if app_label in ("appointments", "reviews"):
                raise LookupError
            return get_model(app_label, model_name, *args, **kwargs)

        with patch(
            "doctors.services.apps.get_model",
            side_effect=missing_shared_model,
        ):
            response = self.client.get(reverse("doctor-dashboard"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["today_appointments"])
        self.assertIsNone(response.data["today_appointment_count"])
        self.assertIsNone(response.data["weekly_completed_appointment_count"])
        self.assertIsNone(response.data["average_rating"])
        self.assertEqual(
            response.data["statistics_status"]["today_appointments"],
            "unavailable",
        )

    def test_dashboard_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(reverse("doctor-dashboard"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


@override_settings(
    DEBUG=True,
    LOCAL_API_TEST_MODE_ENABLED=True,
    CLINICAL_DEV_MODE=False,
    DOCTOR_API_TEST_MODE=False,
)
class DoctorAPITestModeTests(APITestCase):

    def setUp(self):
        User = get_user_model()
        self.doctor_role = Role.objects.create(
            name="Doctor",
            is_active=True,
        )
        self.user = User.objects.create_user(
            email="doctor-create-test@example.com",
            password="Secure-Test-Pass!2026",
            first_name="Test",
            last_name="Doctor",
            role=self.doctor_role,
        )
        self.url = reverse("doctor-list-create")
        self.payload = {
            "user": self.user.pk,
            "specialization": "General Medicine",
            "qualification": "MBBS",
            "experience_years": 5,
            "consultation_fee": "500.00",
            "is_available": True,
        }

    def test_explicit_debug_mode_allows_doctor_apis_without_token(self):
        with self.settings(DOCTOR_API_TEST_MODE=True):
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
            )
            list_response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["count"], 1)

    def test_test_mode_is_disabled_by_default(self):
        response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_test_mode_cannot_be_enabled_when_debug_is_false(self):
        with self.settings(DEBUG=False, DOCTOR_API_TEST_MODE=True):
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_doctor_account_creation_assigns_active_doctor_role(self):
        response = self.client.post(
            reverse("doctor-account-create"),
            {
                "first_name": "Maya",
                "last_name": "Rao",
                "email": "maya.rao@example.com",
                "phone": "9876543210",
                "password": "Strong!Doctor-Test-932",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        with self.settings(DOCTOR_API_TEST_MODE=True):
            response = self.client.post(
                reverse("doctor-account-create"),
                {
                    "first_name": "Maya",
                    "last_name": "Rao",
                    "email": "maya.rao@example.com",
                    "phone": "9876543210",
                    "password": "Strong!Doctor-Test-932",
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "Doctor")
        self.assertNotIn("password", response.data)
        doctor_user = get_user_model().objects.get(pk=response.data["id"])
        self.assertEqual(doctor_user.first_name, "Maya")
        self.assertEqual(doctor_user.last_name, "Rao")
        self.assertEqual(doctor_user.phone, "9876543210")
        self.assertTrue(doctor_user.check_password("Strong!Doctor-Test-932"))

    def test_doctor_profile_rejects_non_doctor_role(self):
        patient_role = Role.objects.create(
            name="Patient",
            is_active=True,
        )
        patient_user = get_user_model().objects.create_user(
            email="patient-not-doctor@example.com",
            password="Secure-Patient-Pass!2026",
            first_name="Pia",
            last_name="Patient",
            role=patient_role,
        )
        payload = dict(self.payload, user=patient_user.pk)

        with self.settings(DOCTOR_API_TEST_MODE=True):
            response = self.client.post(
                self.url,
                payload,
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Doctor role", str(response.data["user"]))

    def test_doctor_profile_rejects_inactive_doctor_role(self):
        self.doctor_role.is_active = False
        self.doctor_role.save(update_fields=["is_active"])

        with self.settings(DOCTOR_API_TEST_MODE=True):
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Doctor role", str(response.data["user"]))

    def test_doctor_profile_prevents_duplicate_creation(self):
        with self.settings(DOCTOR_API_TEST_MODE=True):
            first = self.client.post(
                self.url,
                self.payload,
                format="json",
            )
            duplicate = self.client.post(
                self.url,
                self.payload,
                format="json",
            )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)