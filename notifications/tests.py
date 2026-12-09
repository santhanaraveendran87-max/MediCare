from datetime import date, time, timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Permission, Role, User
from doctors.models import Doctor, DoctorSchedule
from patients.models import PatientProfile

from .models import Notification


def add_permissions(role, *items):
    for module, action in items:
        permission, _ = Permission.objects.get_or_create(
            module=module,
            action=action,
        )
        role.permissions.add(permission)


@override_settings(DEBUG=False, RECEPTIONIST_API_TEST_MODE=False)
class NotificationAPITests(APITestCase):
    def setUp(self):
        self.receptionist_role = Role.objects.create(name="Receptionist")
        add_permissions(
            self.receptionist_role,
            ("appointments", "book_for_patient"),
            ("appointments", "check_in"),
            ("billing", "create"),
            ("billing", "record_payment"),
        )
        self.patient_role = Role.objects.create(name="Patient")
        self.doctor_role = Role.objects.create(name="Doctor")

        self.receptionist = User.objects.create_user(
            email="notif-receptionist@example.test",
            password="Secure-Reception-Pass!2026",
            first_name="Rita",
            last_name="Receptionist",
            role=self.receptionist_role,
        )
        self.other_receptionist = User.objects.create_user(
            email="notif-receptionist-2@example.test",
            password="Secure-Reception-Pass!2026",
            first_name="Neha",
            last_name="Receptionist",
            role=self.receptionist_role,
        )
        self.patient_user = User.objects.create_user(
            email="notif-patient@example.test",
            password="Secure-Patient-Pass!2026",
            first_name="Meera",
            last_name="Patient",
            phone="9876543210",
            role=self.patient_role,
        )
        self.patient = PatientProfile.objects.create(
            user=self.patient_user,
            dob=date(1993, 4, 12),
            gender=PatientProfile.Gender.FEMALE,
            address="10 Main Street",
            pincode="600001",
            city="Chennai",
            district="Chennai",
            state="Tamil Nadu",
            emergency_contact="9876543211",
        )
        self.doctor_user = User.objects.create_user(
            email="notif-doctor@example.test",
            password="Secure-Doctor-Pass!2026",
            first_name="Arun",
            last_name="Menon",
            role=self.doctor_role,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            specialization="Cardiology",
            qualification="MD",
            experience_years=7,
            consultation_fee=Decimal("600.00"),
        )
        self.future_date = timezone.localdate() + timedelta(days=5)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration=30,
        )

    def test_booking_and_billing_create_notifications_and_support_read_flows(self):
        self.client.force_authenticate(user=self.patient_user)
        booking = self.client.post(
            reverse("appointment-list-create"),
            {
                "doctor": self.doctor.pk,
                "date": self.future_date.isoformat(),
                "start_time": "09:00:00",
                "reason": "Routine check",
            },
            format="json",
        )
        self.assertEqual(booking.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.receptionist)
        invoice = self.client.post(
            reverse("billing-invoice-list-create"),
            {"appointment": booking.data["id"]},
            format="json",
        )
        self.assertEqual(invoice.status_code, status.HTTP_201_CREATED)

        unread = self.client.get(reverse("notification-unread-count"))
        self.assertEqual(unread.status_code, status.HTTP_200_OK)
        self.assertEqual(unread.data["unread_count"], 2)

        listed = self.client.get(reverse("notification-list"))
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(listed.data["count"], 2)
        first_id = listed.data["results"][0]["id"]

        mark_one = self.client.post(
            reverse("notification-mark-read", args=[first_id]),
        )
        self.assertEqual(mark_one.status_code, status.HTTP_200_OK)
        self.assertTrue(mark_one.data["is_read"])
        self.assertIsNotNone(mark_one.data["read_at"])

        unread_after_one = self.client.get(reverse("notification-unread-count"))
        self.assertEqual(unread_after_one.data["unread_count"], 1)

        unread_filter = self.client.get(
            reverse("notification-list"),
            {"is_read": "false"},
        )
        self.assertEqual(unread_filter.data["count"], 1)

        mark_all = self.client.post(reverse("notification-mark-all-read"))
        self.assertEqual(mark_all.status_code, status.HTTP_200_OK)
        self.assertEqual(mark_all.data["updated_count"], 1)
        self.assertEqual(mark_all.data["unread_count"], 0)

        other_unread = Notification.objects.filter(
            recipient=self.other_receptionist,
            is_read=False,
        ).count()
        self.assertEqual(other_unread, 2)

    def test_notifications_are_scoped_and_require_auth(self):
        other_notification = Notification.objects.create(
            recipient=self.other_receptionist,
            title="Private",
            message="Only for second receptionist",
        )

        self.client.force_authenticate(user=self.receptionist)
        list_resp = self.client.get(reverse("notification-list"))
        mark_other = self.client.post(
            reverse("notification-mark-read", args=[other_notification.pk]),
        )
        self.assertEqual(list_resp.data["count"], 0)
        self.assertEqual(mark_other.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=None)
        unauth = self.client.get(reverse("notification-list"))
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)
