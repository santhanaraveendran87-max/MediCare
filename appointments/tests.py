from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import ProgrammingError, close_old_connections
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from doctors.models import Doctor, DoctorLeave, DoctorSchedule
from departments.models import Department
from patients.models import PatientProfile

from .models import Appointment
from .services.booking import create_appointment
from .services.common import AppointmentConflict


def add_permissions(role, *items):
    for module, action in items:
        permission, _ = Permission.objects.get_or_create(
            module=module,
            action=action,
        )
        role.permissions.add(permission)


@override_settings(DEBUG=False, PATIENT_API_TEST_MODE=False)
class AppointmentAPITests(APITestCase):

    def setUp(self):
        self.patient_role = Role.objects.create(name="Appointment patient")
        add_permissions(
            self.patient_role,
            ("appointments", "view_own"),
        )
        self.doctor_role = Role.objects.create(name="Appointment doctor")
        add_permissions(
            self.doctor_role,
            ("appointments", "view_own"),
            ("doctors", "manage_appointments"),
        )
        self.receptionist_role = Role.objects.create(
            name="Appointment receptionist"
        )
        add_permissions(
            self.receptionist_role,
            ("appointments", "view_queue"),
            ("appointments", "view_receptionist_dashboard"),
            ("appointments", "check_in"),
        )

        self.patient_user = User.objects.create_user(
            email="appointment-patient@example.com",
            password="Secure-Patient-Pass!2026",
            first_name="Asha",
            last_name="Patient",
            phone="9876543210",
            role=self.patient_role,
        )
        self.patient = PatientProfile.objects.create(
            user=self.patient_user,
            dob=date(1990, 1, 1),
            gender=PatientProfile.Gender.FEMALE,
            address="Test address",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )
        self.doctor_user = User.objects.create_user(
            email="appointment-doctor@example.com",
            password="Secure-Doctor-Pass!2026",
            first_name="Doctor",
            last_name="One",
            role=self.doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            department=Department.objects.create(name="Appointment Department"),
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="500.00",
        )
        self.future_date = timezone.localdate() + timedelta(days=7)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration=30,
        )
        self.receptionist = User.objects.create_user(
            email="receptionist@example.com",
            password="Secure-Reception-Pass!2026",
            first_name="Reception",
            last_name="Staff",
            role=self.receptionist_role,
        )
        self.client.force_authenticate(user=self.patient_user)

    def book(self, start_time="09:00:00", **extra):
        data = {
            "doctor": self.doctor.pk,
            "date": self.future_date.isoformat(),
            "start_time": start_time,
            "reason": "General consultation",
        }
        data.update(extra)
        return self.client.post(
            reverse("appointment-list-create"),
            data,
            format="json",
        )

    def test_available_slots_exclude_booked_slots_and_restore_cancelled_slots(self):
        url = reverse("doctor-available-slots", args=[self.doctor.pk])
        response = self.client.get(url, {"date": self.future_date.isoformat()})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total_slots"], 6)
        self.assertEqual(response.data["available_slots_count"], 6)

        booking = self.book("09:30:00")
        self.assertEqual(booking.status_code, status.HTTP_201_CREATED)
        response = self.client.get(url, {"date": self.future_date.isoformat()})
        self.assertEqual(response.data["available_slots_count"], 5)

        cancelled = self.client.post(
            reverse("appointment-cancel", args=[booking.data["id"]])
        )
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        response = self.client.get(url, {"date": self.future_date.isoformat()})
        self.assertEqual(response.data["available_slots_count"], 6)

    def test_slot_api_rejects_dates_outside_booking_window(self):
        url = reverse("doctor-available-slots", args=[self.doctor.pk])
        response = self.client.get(
            url,
            {"date": (timezone.localdate() + timedelta(days=31)).isoformat()},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_booking_derives_server_fields_and_sequential_tokens(self):
        first = self.book("09:00:00")
        second = self.book("09:30:00")

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data["end_time"], "09:30:00")
        self.assertEqual(first.data["token_number"], 1)
        self.assertEqual(second.data["token_number"], 2)
        self.assertEqual(first.data["patient_name"], "Asha Patient")
        self.assertEqual(first.data["doctor_name"], "Doctor One")
        self.assertEqual(first.data["booked_by"], self.patient_user.pk)
        self.assertEqual(first.data["status"], Appointment.Status.BOOKED)

    def test_booking_rejects_protected_fields_and_duplicate_slots(self):
        protected = self.book(
            status=Appointment.Status.COMPLETED,
            token_number=99,
        )
        self.assertEqual(protected.status_code, status.HTTP_400_BAD_REQUEST)

        first = self.book("09:00:00")
        duplicate = self.book("09:00:00")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)

    def test_booking_rejects_patient_overlap_across_doctors(self):
        first = self.book("09:00:00")
        other_user = User.objects.create_user(
            email="second-doctor@example.com",
            password="Secure-Doctor-Pass!2026",
            first_name="Doctor",
            last_name="Two",
            role=self.doctor_role,
        )
        other_doctor = Doctor.objects.create(
            user=other_user,
            department=self.doctor.department,
            specialization="Cardiology",
            qualification="MBBS",
            experience_years=8,
            consultation_fee="700.00",
        )
        DoctorSchedule.objects.create(
            doctor=other_doctor,
            day_of_week=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration=30,
        )

        overlap = self.client.post(
            reverse("appointment-list-create"),
            {
                "doctor": other_doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "09:00:00",
                "reason": "Overlapping consultation",
            },
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(overlap.status_code, status.HTTP_409_CONFLICT)

    def test_patient_appointment_list_is_scoped_to_owner(self):
        created = self.book()
        response = self.client.get(reverse("appointment-list-create"))

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["patient"], self.patient.pk)

    def test_appointment_list_can_filter_by_doctor_department(self):
        created = self.book()
        response = self.client.get(
            reverse("appointment-list-create"),
            {"department": self.doctor.department_id},
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_rescheduling_preserves_original_booking_on_conflict(self):
        original = self.book("09:00:00")
        self.book("09:30:00")

        response = self.client.post(
            reverse("appointment-reschedule", args=[original.data["id"]]),
            {
                "date": self.future_date.isoformat(),
                "start_time": "09:30:00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        appointment = Appointment.objects.get(pk=original.data["id"])
        self.assertEqual(appointment.start_time, time(9, 0))

    def test_cancellation_inside_two_hour_window_is_rejected(self):
        now = timezone.localtime()
        start = (now + timedelta(hours=1)).time().replace(tzinfo=None)
        end = (now + timedelta(hours=1, minutes=30)).time().replace(
            tzinfo=None
        )
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            date=timezone.localdate(),
            start_time=start,
            end_time=end,
            token_number=1,
            reason="Near-term appointment",
            booked_by=self.patient_user,
        )

        response = self.client.post(
            reverse("appointment-cancel", args=[appointment.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.BOOKED)

    def test_status_transitions_and_invalid_transition(self):
        booked = self.book()
        appointment_id = booked.data["id"]
        status_url = reverse("appointment-status", args=[appointment_id])

        invalid = self.client.patch(
            status_url,
            {"status": Appointment.Status.CHECKED_IN},
            format="json",
        )
        self.assertEqual(invalid.status_code, status.HTTP_403_FORBIDDEN)

        invalid_transition = self.client.patch(
            status_url,
            {"status": Appointment.Status.COMPLETED},
            format="json",
        )
        self.assertEqual(
            invalid_transition.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.client.force_authenticate(user=self.receptionist)
        checked_in = self.client.patch(
            status_url,
            {"status": Appointment.Status.CHECKED_IN},
            format="json",
        )
        self.assertEqual(checked_in.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.doctor_user)
        consulting = self.client.patch(
            status_url,
            {"status": Appointment.Status.IN_CONSULTATION},
            format="json",
        )
        completed = self.client.patch(
            status_url,
            {"status": Appointment.Status.COMPLETED},
            format="json",
        )
        self.assertEqual(consulting.status_code, status.HTTP_200_OK)
        self.assertEqual(completed.status_code, status.HTTP_200_OK)

        repeated = self.client.patch(
            status_url,
            {"status": Appointment.Status.BOOKED},
            format="json",
        )
        self.assertEqual(repeated.status_code, status.HTTP_400_BAD_REQUEST)

    def test_receptionist_queue_and_dashboard_report_billing_unavailable(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            date=timezone.localdate(),
            start_time=time(9, 0),
            end_time=time(9, 30),
            token_number=1,
            reason="Today's appointment",
            booked_by=self.receptionist,
        )
        self.client.force_authenticate(user=self.receptionist)

        queue = self.client.get(reverse("appointment-queue-today"))
        dashboard = self.client.get(reverse("receptionist-dashboard"))

        self.assertEqual(queue.status_code, status.HTTP_200_OK)
        self.assertEqual(queue.data["queue"][0]["appointment_id"], appointment.pk)
        self.assertEqual(queue.data["summary"]["booked"], 1)
        self.assertEqual(dashboard.status_code, status.HTTP_200_OK)
        self.assertTrue(dashboard.data["billing"]["available"])
        self.assertEqual(
            dashboard.data["billing"]["unpaid_invoice_count"],
            0,
        )
        self.assertEqual(
            dashboard.data["billing"]["outstanding_amount"],
            "0.00",
        )

    def test_no_show_command_is_safe_to_repeat(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            date=yesterday,
            start_time=time(9, 0),
            end_time=time(9, 30),
            token_number=1,
            reason="Missed appointment",
            booked_by=self.receptionist,
        )

        call_command("mark_no_show")
        call_command("mark_no_show")

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.NO_SHOW)


@override_settings(
    DEBUG=True,
    LOCAL_API_TEST_MODE_ENABLED=True,
    CLINICAL_DEV_MODE=False,
    DOCTOR_API_TEST_MODE=True,
    APPOINTMENT_API_TEST_MODE=True,
)
class AppointmentAPITestModeTests(APITestCase):

    def setUp(self):
        patient_role = Role.objects.create(name="Local test patient")
        patient_user = User.objects.create_user(
            email="local-test-patient@example.com",
            password="Secure-Local-Patient-Pass!2026",
            first_name="Local",
            last_name="Patient",
            role=patient_role,
        )
        self.patient = PatientProfile.objects.create(
            user=patient_user,
            dob=date(1990, 1, 1),
            gender=PatientProfile.Gender.OTHER,
            address="Test address",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )
        doctor_role = Role.objects.create(name="Local test doctor")
        doctor_user = User.objects.create_user(
            email="local-test-doctor@example.com",
            password="Secure-Local-Doctor-Pass!2026",
            first_name="Local",
            last_name="Doctor",
            role=doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=doctor_user,
            department=Department.objects.create(name="Local Test Department"),
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="500.00",
        )
        self.future_date = timezone.localdate() + timedelta(days=7)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            slot_duration=30,
        )

    def test_local_no_auth_slots_and_booking_use_dummy_administrator(self):
        slots_response = self.client.get(
            reverse("doctor-available-slots", args=[self.doctor.pk]),
            {"date": self.future_date.isoformat()},
        )
        booking_response = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "09:00:00",
                "reason": "Local development test",
            },
            format="json",
        )

        self.assertEqual(slots_response.status_code, status.HTTP_200_OK)
        self.assertEqual(booking_response.status_code, status.HTTP_201_CREATED)
        dev_admin = User.objects.get(
            email="medicare-dev-admin@localhost.invalid",
        )
        self.assertEqual(booking_response.data["booked_by"], dev_admin.pk)
        self.assertTrue(dev_admin.is_superuser)
        self.assertFalse(dev_admin.has_usable_password())

    def test_external_host_and_client_cannot_use_test_mode(self):
        response = self.client.get(
            reverse("doctor-available-slots", args=[self.doctor.pk]),
            {"date": self.future_date.isoformat()},
            REMOTE_ADDR="203.0.113.10",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(
            User.objects.filter(
                email="medicare-dev-admin@localhost.invalid",
            ).exists()
        )

    def test_non_local_host_cannot_use_test_mode(self):
        with self.settings(ALLOWED_HOSTS=["api.example.com"]):
            response = self.client.get(
                reverse("doctor-available-slots", args=[self.doctor.pk]),
                {"date": self.future_date.isoformat()},
                HTTP_HOST="api.example.com",
                REMOTE_ADDR="127.0.0.1",
            )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(
            User.objects.filter(
                email="medicare-dev-admin@localhost.invalid",
            ).exists()
        )

    def test_test_mode_requires_isolated_database_gate(self):
        with self.settings(LOCAL_API_TEST_MODE_ENABLED=False):
            response = self.client.get(
                reverse("doctor-available-slots", args=[self.doctor.pk]),
                {"date": self.future_date.isoformat()},
            )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_created_doctor_can_be_scheduled_and_booked_without_auth(self):
        doctor_role = Role.objects.create(name="Doctor", is_active=True)
        account_response = self.client.post(
            reverse("doctor-account-create"),
            {
                "first_name": "New",
                "last_name": "Doctor",
                "email": "new-local-doctor@example.com",
                "phone": "9876500012",
                "password": "Secure!New-Doctor-2026",
            },
            format="json",
        )
        self.assertEqual(
            account_response.status_code,
            status.HTTP_201_CREATED,
        )
        doctor_user = User.objects.get(pk=account_response.data["id"])
        self.assertEqual(doctor_user.role, doctor_role)

        profile_response = self.client.post(
            reverse("doctor-list-create"),
            {
                "user": doctor_user.pk,
                "department": self.doctor.department_id,
                "specialization": "General Medicine",
                "qualification": "MBBS, MD",
                "experience_years": 8,
                "consultation_fee": "500.00",
                "is_available": True,
            },
            format="json",
        )
        self.assertEqual(profile_response.status_code, status.HTTP_201_CREATED)
        doctor_id = profile_response.data["id"]

        schedule_response = self.client.post(
            reverse("doctor-schedule-list-create"),
            {
                "doctor": doctor_id,
                "day_of_week": self.future_date.weekday(),
                "start_time": "09:00:00",
                "end_time": "10:00:00",
                "slot_duration": 30,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(
            schedule_response.status_code,
            status.HTTP_201_CREATED,
        )

        slots_response = self.client.get(
            reverse("doctor-available-slots", args=[doctor_id]),
            {"date": self.future_date.isoformat()},
        )
        booking_response = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": self.patient.pk,
                "doctor": doctor_id,
                "date": self.future_date.isoformat(),
                "start_time": "09:00:00",
                "reason": "New doctor integration test",
            },
            format="json",
        )

        self.assertEqual(slots_response.status_code, status.HTTP_200_OK)
        self.assertEqual(slots_response.data["available_slots_count"], 2)
        self.assertEqual(booking_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(booking_response.data["doctor"], doctor_id)


@override_settings(
    DEBUG=True,
    LOCAL_API_TEST_MODE_ENABLED=True,
    CLINICAL_DEV_MODE=False,
    DOCTOR_API_TEST_MODE=False,
    PATIENT_API_TEST_MODE=False,
    APPOINTMENT_API_TEST_MODE=False,
    RECEPTIONIST_API_TEST_MODE=True,
)
class ReceptionistDevelopmentAPITests(APITestCase):

    def setUp(self):
        call_command("seed_receptionist_data", verbosity=0)
        self.receptionist = User.objects.get(
            email=settings.RECEPTIONIST_DEV_EMAIL,
        )

    def test_seed_command_is_idempotent_and_creates_synthetic_records(self):
        call_command("seed_receptionist_data", verbosity=0)

        self.assertEqual(PatientProfile.objects.count(), 5)
        self.assertEqual(Doctor.objects.count(), 3)
        self.assertEqual(DoctorSchedule.objects.count(), 21)
        self.assertEqual(DoctorLeave.objects.count(), 3)
        self.assertEqual(Appointment.objects.count(), 9)
        self.assertFalse(self.receptionist.is_staff)
        self.assertFalse(self.receptionist.is_superuser)
        self.assertFalse(self.receptionist.has_usable_password())

    def test_seed_command_rejects_unexpected_receptionist_permissions(self):
        unsafe_permission = Permission.objects.create(
            module="doctors",
            action="manage_schedules",
        )
        self.receptionist.role.permissions.add(unsafe_permission)

        with self.assertRaisesMessage(
            CommandError,
            "permissions outside the local least-privilege allowlist",
        ):
            call_command("seed_receptionist_data", verbosity=0)

    def test_seed_command_requires_receptionist_test_mode(self):
        with self.settings(RECEPTIONIST_API_TEST_MODE=False):
            with self.assertRaisesMessage(
                CommandError,
                "RECEPTIONIST_API_TEST_MODE",
            ):
                call_command("seed_receptionist_data", verbosity=0)

    def test_receptionist_can_register_and_update_patients(self):
        registration = self.client.post(
            reverse("patient-create"),
            {
                "first_name": "Walk-in",
                "last_name": "Patient",
                "email": "walk-in.receptionist@example.test",
                "password": "Strong-Walkin-Password-2026!",
                "phone": "9876504099",
                "dob": "1992-06-15",
                "gender": PatientProfile.Gender.OTHER,
                "blood_group": "O+",
                "address": "11 Synthetic Reception Road",
                "pincode": "600001",
                "city": "Chennai",
                "district": "Chennai",
                "state": "Tamil Nadu",
                "emergency_contact": "9876504098",
                "allergies": "",
            },
            format="json",
        )
        self.assertEqual(registration.status_code, status.HTTP_201_CREATED)
        patient_id = registration.data["patient"]["id"]

        update = self.client.patch(
            reverse("patient-detail", args=[patient_id]),
            {
                "phone": "9876504097",
                "city": "Chennai Central",
            },
            format="json",
        )
        self.assertEqual(update.status_code, status.HTTP_200_OK)
        self.assertEqual(update.data["patient"]["phone"], "9876504097")
        self.assertEqual(update.data["patient"]["city"], "Chennai Central")

    def test_receptionist_can_read_patient_doctor_appointment_and_queue_data(self):
        patient_list = self.client.get(reverse("patient-create"))
        patient_detail = self.client.get(
            reverse("patient-detail", args=[PatientProfile.objects.first().pk])
        )
        doctor_list = self.client.get(reverse("doctor-list-create"))
        searched_doctors = self.client.get(
            reverse("doctor-list-create"),
            {"search": "receptionist.doctor.1@example.test"},
        )
        schedule_list = self.client.get(
            reverse("doctor-schedule-list-create")
        )
        leave_list = self.client.get(reverse("doctor-leave-list-create"))
        appointment_list = self.client.get(
            reverse("appointment-list-create")
        )
        queue = self.client.get(reverse("queue-today"))
        checked_in_queue = self.client.get(
            reverse("queue-today"),
            {"status": Appointment.Status.CHECKED_IN},
        )
        dashboard = self.client.get(reverse("receptionist-dashboard"))

        self.assertEqual(patient_list.status_code, status.HTTP_200_OK)
        self.assertEqual(patient_list.data["count"], 5)
        self.assertEqual(patient_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(doctor_list.status_code, status.HTTP_200_OK)
        self.assertEqual(doctor_list.data["count"], 3)
        self.assertEqual(searched_doctors.status_code, status.HTTP_200_OK)
        self.assertEqual(searched_doctors.data["count"], 1)
        self.assertEqual(schedule_list.status_code, status.HTTP_200_OK)
        self.assertEqual(schedule_list.data["count"], 21)
        self.assertEqual(leave_list.status_code, status.HTTP_200_OK)
        self.assertEqual(leave_list.data["count"], 3)
        self.assertEqual(appointment_list.status_code, status.HTTP_200_OK)
        self.assertEqual(appointment_list.data["count"], 9)
        self.assertEqual(queue.status_code, status.HTTP_200_OK)
        self.assertEqual(queue.data["total_appointments"], 6)
        self.assertEqual(
            checked_in_queue.data["total_appointments"],
            1,
        )
        self.assertEqual(dashboard.status_code, status.HTTP_200_OK)
        self.assertEqual(dashboard.data["appointments"]["total"], 6)
        self.assertTrue(dashboard.data["billing"]["available"])
        self.assertEqual(
            dashboard.data["billing"]["outstanding_amount"],
            "0.00",
        )

    def test_receptionist_can_book_but_cannot_manage_clinical_resources(self):
        patient = PatientProfile.objects.first()
        doctor = Doctor.objects.first()
        future_date = timezone.localdate() + timedelta(days=7)

        booking = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": patient.pk,
                "doctor": doctor.pk,
                "date": future_date.isoformat(),
                "start_time": "09:00:00",
                "reason": "Receptionist workflow test",
            },
            format="json",
        )
        self.assertEqual(booking.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            booking.data["booked_by"],
            self.receptionist.pk,
        )
        self.assertEqual(booking.data["patient_phone"], patient.user.phone)
        self.assertEqual(
            booking.data["booked_by_email"],
            self.receptionist.email,
        )

        doctor_creation = self.client.post(
            reverse("doctor-list-create"),
            {
                "user": doctor.user_id,
                "specialization": doctor.specialization,
                "qualification": doctor.qualification,
                "experience_years": doctor.experience_years,
                "consultation_fee": str(doctor.consultation_fee),
                "is_available": True,
            },
            format="json",
        )
        schedule = DoctorSchedule.objects.filter(doctor=doctor).first()
        schedule_update = self.client.patch(
            reverse("doctor-schedule-detail", args=[schedule.pk]),
            {"is_active": False},
            format="json",
        )
        checked_in = Appointment.objects.get(
            status=Appointment.Status.CHECKED_IN,
        )
        clinical_transition = self.client.patch(
            reverse("appointment-status", args=[checked_in.pk]),
            {"status": Appointment.Status.IN_CONSULTATION},
            format="json",
        )

        self.assertEqual(
            doctor_creation.status_code,
            status.HTTP_403_FORBIDDEN,
        )
        leave_creation = self.client.post(
            reverse("doctor-leave-list-create"),
            {
                "doctor": doctor.pk,
                "leave_date": (future_date + timedelta(days=2)).isoformat(),
                "reason": "Not allowed for receptionists",
            },
            format="json",
        )
        self.assertEqual(
            schedule_update.status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            leave_creation.status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            clinical_transition.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_receptionist_can_reschedule_cancel_check_in_and_mark_no_show(self):
        patient = PatientProfile.objects.first()
        doctor = Doctor.objects.first()
        future_date = timezone.localdate() + timedelta(days=7)
        reschedule_date = future_date + timedelta(days=1)

        booking = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": patient.pk,
                "doctor": doctor.pk,
                "date": future_date.isoformat(),
                "start_time": "13:00:00",
                "reason": "Appointment workflow test",
            },
            format="json",
        )
        self.assertEqual(booking.status_code, status.HTTP_201_CREATED)
        appointment_id = booking.data["id"]

        rescheduled = self.client.post(
            reverse("appointment-reschedule", args=[appointment_id]),
            {
                "date": reschedule_date.isoformat(),
                "start_time": "14:00:00",
            },
            format="json",
        )
        self.assertEqual(rescheduled.status_code, status.HTTP_200_OK)
        self.assertEqual(rescheduled.data["date"], reschedule_date.isoformat())

        cancelled = self.client.post(
            reverse("appointment-cancel", args=[appointment_id]),
        )
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertEqual(
            cancelled.data["status"],
            Appointment.Status.CANCELLED,
        )

        booked = Appointment.objects.get(
            status=Appointment.Status.BOOKED,
            date=timezone.localdate(),
        )
        checked_in = self.client.patch(
            reverse("appointment-status", args=[booked.pk]),
            {"status": Appointment.Status.CHECKED_IN},
            format="json",
        )
        self.assertEqual(checked_in.status_code, status.HTTP_200_OK)

        overdue = Appointment.objects.filter(
            status=Appointment.Status.BOOKED,
            date=timezone.localdate() - timedelta(days=1),
        ).order_by("pk").first()
        self.assertIsNotNone(overdue)
        no_show = self.client.patch(
            reverse("appointment-status", args=[overdue.pk]),
            {"status": Appointment.Status.NO_SHOW},
            format="json",
        )
        self.assertEqual(no_show.status_code, status.HTTP_200_OK)
        self.assertEqual(no_show.data["status"], Appointment.Status.NO_SHOW)

    def test_receptionist_availability_filters_and_role_permissions_are_dynamic(self):
        available_on = timezone.localdate() + timedelta(days=7)
        filtered = self.client.get(
            reverse("doctor-list-create"),
            {
                "consultation_fee_min": "500",
                "consultation_fee_max": "700",
                "available_on": available_on.isoformat(),
            },
        )
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual(filtered.data["count"], 3)

        unrated = self.client.get(
            reverse("doctor-list-create"),
            {"minimum_rating": "4"},
        )
        self.assertEqual(unrated.status_code, status.HTTP_200_OK)
        self.assertEqual(unrated.data["count"], 0)

        permission = self.receptionist.role.permissions.get(
            module="patients",
            action="view",
        )
        self.receptionist.role.permissions.remove(permission)
        denied = self.client.get(reverse("patient-create"))
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_inactive_receptionist_and_non_local_requests_are_denied(self):
        self.receptionist.is_active = False
        self.receptionist.save(update_fields=["is_active"])
        inactive_response = self.client.get(reverse("patient-create"))
        self.assertEqual(
            inactive_response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.receptionist.is_active = True
        self.receptionist.save(update_fields=["is_active"])
        remote_response = self.client.get(
            reverse("patient-create"),
            REMOTE_ADDR="203.0.113.25",
        )
        self.assertEqual(
            remote_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


@override_settings(DEBUG=False, PATIENT_API_TEST_MODE=False)
class AppointmentConcurrencyTests(TransactionTestCase):

    reset_sequences = True

    def setUp(self):
        role = Role.objects.create(name="Concurrent patient")
        self.patient_user = User.objects.create_user(
            email="concurrent-patient@example.com",
            password="Secure-Concurrent-Pass!2026",
            first_name="Concurrent",
            last_name="Patient",
            role=role,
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
        doctor_role = Role.objects.create(name="Concurrent doctor")
        doctor_user = User.objects.create_user(
            email="concurrent-doctor@example.com",
            password="Secure-Doctor-Pass!2026",
            first_name="Concurrent",
            last_name="Doctor",
            role=doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=doctor_user,
            department=Department.objects.create(name="Concurrent Department"),
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="500.00",
        )
        self.future_date = timezone.localdate() + timedelta(days=7)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            slot_duration=30,
        )

    def test_parallel_requests_cannot_book_the_same_doctor_slot(self):
        def reserve_slot():
            close_old_connections()
            patient_user = User.objects.get(pk=self.patient_user.pk)
            try:
                create_appointment(
                    actor=patient_user,
                    patient=self.patient.pk,
                    doctor=self.doctor.pk,
                    date=self.future_date,
                    start_time=time(9, 0),
                    reason="Concurrent booking",
                )
                return "booked"
            except AppointmentConflict:
                return "conflict"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: reserve_slot(), range(2)))

        self.assertCountEqual(results, ["booked", "conflict"])
        self.assertEqual(Appointment.objects.count(), 1)


@override_settings(
    DEBUG=False,
    RECEPTIONIST_API_TEST_MODE=False,
    APPOINTMENT_API_TEST_MODE=False,
)
class ReceptionistAppointmentBookingTests(APITestCase):

    def setUp(self):
        self.receptionist_role = Role.objects.create(
            name="Receptionist",
            is_active=True,
        )
        add_permissions(
            self.receptionist_role,
            ("appointments", "book_for_patient"),
            ("appointments", "view"),
        )
        self.patient_role = Role.objects.create(name="Patient", is_active=True)
        self.doctor_role = Role.objects.create(name="Doctor", is_active=True)

        self.receptionist = User.objects.create_user(
            email="jwt-receptionist@example.test",
            password="Secure-Reception-Pass!2026",
            first_name="Anjali",
            last_name="Receptionist",
            phone="9876505010",
            role=self.receptionist_role,
        )
        self.patient_user = User.objects.create_user(
            email="jwt-patient@example.test",
            password="Secure-Patient-Pass!2026",
            first_name="Anjali",
            last_name="Patient",
            phone="9876543210",
            role=self.patient_role,
        )
        self.patient = PatientProfile.objects.create(
            user=self.patient_user,
            dob=date(1993, 2, 10),
            gender=PatientProfile.Gender.FEMALE,
            address="12 MG Road",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )
        self.doctor_user = User.objects.create_user(
            email="jwt-doctor@example.test",
            password="Secure-Doctor-Pass!2026",
            first_name="Arun",
            last_name="Doctor",
            role=self.doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            department=Department.objects.create(name="Receptionist Department"),
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=5,
            consultation_fee="500.00",
            is_available=True,
        )
        self.future_date = timezone.localdate() + timedelta(days=5)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(13, 0),
            slot_duration=30,
            is_active=True,
        )
        login = self.client.post(
            reverse("auth-login-receptionist"),
            {
                "email": self.receptionist.email,
                "password": "Secure-Reception-Pass!2026",
            },
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.access_token = login.data["access"]

    def _auth_headers(self, token=None):
        return {
            "HTTP_AUTHORIZATION": f"Bearer {token or self.access_token}",
        }

    def test_receptionist_jwt_booking_succeeds_and_ignores_notification_db_error(self):
        with patch(
            "notifications.services.Notification.objects.bulk_create",
            side_effect=ProgrammingError('relation "notifications_notification" does not exist'),
        ):
            response = self.client.post(
                reverse("appointment-list-create"),
                {
                    "patient": self.patient.pk,
                    "doctor": self.doctor.pk,
                    "date": self.future_date.isoformat(),
                    "start_time": "11:00:00",
                    "reason": "Follow-up consultation",
                },
                format="json",
                **self._auth_headers(),
            )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["patient"], self.patient.pk)
        self.assertEqual(response.data["doctor"], self.doctor.pk)
        self.assertEqual(response.data["start_time"], "11:00:00")
        self.assertEqual(response.data["end_time"], "11:30:00")
        self.assertEqual(response.data["token_number"], 1)
        self.assertEqual(response.data["status"], Appointment.Status.BOOKED)
        self.assertEqual(response.data["booked_by"], self.receptionist.pk)
        self.assertEqual(
            response.data["booked_by_email"],
            self.receptionist.email,
        )
        self.assertEqual(Appointment.objects.count(), 1)

    def test_receptionist_booking_validations_conflicts_and_patient_self_booking(self):
        non_dict = self.client.post(
            reverse("appointment-list-create"),
            [],
            format="json",
            **self._auth_headers(),
        )
        self.assertEqual(non_dict.status_code, status.HTTP_400_BAD_REQUEST)

        missing_patient = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": 99999,
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "11:00:00",
                "reason": "Missing patient",
            },
            format="json",
            **self._auth_headers(),
        )
        self.assertEqual(missing_patient.status_code, status.HTTP_404_NOT_FOUND)

        leave_date = self.future_date + timedelta(days=7)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=leave_date.weekday(),
            start_time=time(9, 0),
            end_time=time(13, 0),
            slot_duration=30,
            is_active=True,
        ) if leave_date.weekday() != self.future_date.weekday() else None
        DoctorLeave.objects.create(
            doctor=self.doctor,
            leave_date=leave_date,
            reason="Leave day",
        )
        on_leave = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "date": leave_date.isoformat(),
                "start_time": "11:00:00",
                "reason": "Doctor on leave",
            },
            format="json",
            **self._auth_headers(),
        )
        self.assertEqual(on_leave.status_code, status.HTTP_400_BAD_REQUEST)

        first = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "11:00:00",
                "reason": "First visit",
            },
            format="json",
            **self._auth_headers(),
        )
        duplicate = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "11:00:00",
                "reason": "Duplicate slot",
            },
            format="json",
            **self._auth_headers(),
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)

        self.receptionist.role.permissions.clear()
        forbidden = self.client.post(
            reverse("appointment-list-create"),
            {
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "11:30:00",
                "reason": "No permission",
            },
            format="json",
            **self._auth_headers(),
        )
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        patient_login = self.client.post(
            reverse("auth-login-patient"),
            {
                "email": self.patient_user.email,
                "password": "Secure-Patient-Pass!2026",
            },
            format="json",
        )
        self.assertEqual(patient_login.status_code, status.HTTP_200_OK)
        self_booking = self.client.post(
            reverse("appointment-list-create"),
            {
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "12:00:00",
                "reason": "Self booking",
            },
            format="json",
            **self._auth_headers(patient_login.data["access"]),
        )
        self.assertEqual(self_booking.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self_booking.data["token_number"], 2)
        self.assertEqual(self_booking.data["booked_by"], self.patient_user.pk)
