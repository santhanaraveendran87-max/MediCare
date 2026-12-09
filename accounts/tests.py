from datetime import timedelta

from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, APITestCase, force_authenticate
from rest_framework.views import APIView

from appointments.models import Appointment
from billing.models import Invoice
from departments.models import Department
from doctors.models import Doctor
from patients.models import PatientProfile
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from .models import AuditLog, Permission, Role, User
from .permissions import HasPermission, HasRolePermission
from .role_permissions import DEFAULT_ROLE_PERMISSIONS


class PermissionProbeView(APIView):
    permission_classes = [HasPermission("departments.read")]

    def get(self, request):
        return Response({"ok": True})


class SeedRolesPermissionTests(APITestCase):

    def test_seed_roles_assigns_and_repairs_staff_permissions(self):
        call_command("seed_roles", verbosity=0)

        for role_name, expected_permissions in DEFAULT_ROLE_PERMISSIONS.items():
            role = Role.objects.get(name=role_name)
            self.assertTrue(role.is_system)
            actual_permissions = set(
                role.permissions.values_list("module", "action")
            )
            self.assertTrue(
                set(expected_permissions).issubset(actual_permissions),
                msg=f"Missing permissions for {role_name}",
            )

        doctor_role = Role.objects.get(name="Doctor")
        doctor_role.permissions.clear()
        call_command("seed_roles", verbosity=0)
        self.assertTrue(
            set(DEFAULT_ROLE_PERMISSIONS["Doctor"]).issubset(
                set(doctor_role.permissions.values_list("module", "action"))
            )
        )


@override_settings(
    DEBUG=True,
    LOCAL_API_TEST_MODE_ENABLED=True,
    RECEPTIONIST_API_TEST_MODE=True,
)
class ReceptionistAccountAPITests(APITestCase):

    def setUp(self):
        self.role = Role.objects.create(
            name="Receptionist",
            is_active=True,
        )
        self.list_url = reverse("receptionist-account-list-create")

    @staticmethod
    def account_payload(**overrides):
        payload = {
            "first_name": "Rita",
            "last_name": "Receptionist",
            "email": "rita.receptionist@example.test",
            "phone": "9876505010",
            "password": "Secure-Account-Pass!2026",
        }
        payload.update(overrides)
        return payload

    def test_create_list_retrieve_update_and_deactivate_receptionist(self):
        created = self.client.post(
            self.list_url,
            self.account_payload(),
            format="json",
        )

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["role"], "Receptionist")
        self.assertNotIn("password", created.data)
        account_id = created.data["id"]
        account = User.objects.get(pk=account_id)
        self.assertEqual(account.role, self.role)
        self.assertTrue(account.check_password("Secure-Account-Pass!2026"))
        self.assertFalse(account.is_staff)
        self.assertFalse(account.is_superuser)

        listed = self.client.get(self.list_url)
        retrieved = self.client.get(
            reverse("receptionist-account-detail", args=[account_id]),
        )
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(listed.data["count"], 1)
        self.assertEqual(retrieved.status_code, status.HTTP_200_OK)

        updated = self.client.patch(
            reverse("receptionist-account-detail", args=[account_id]),
            {"phone": "9876505011", "first_name": "Rina"},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["first_name"], "Rina")
        self.assertEqual(updated.data["phone"], "9876505011")

        deleted = self.client.delete(
            reverse("receptionist-account-detail", args=[account_id]),
        )
        account.refresh_from_db()
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(account.is_active)
        self.assertTrue(
            User.objects.filter(
                pk=account_id,
                role=self.role,
            ).exists()
        )

    def test_registration_rejects_duplicate_email_and_privilege_assignment(self):
        first = self.client.post(
            self.list_url,
            self.account_payload(),
            format="json",
        )
        duplicate = self.client.post(
            self.list_url,
            self.account_payload(email="RITA.RECEPTIONIST@example.test"),
            format="json",
        )
        role_assignment = self.client.post(
            self.list_url,
            self.account_payload(
                email="another.receptionist@example.test",
                role="Admin",
            ),
            format="json",
        )
        superuser_assignment = self.client.post(
            self.list_url,
            self.account_payload(
                email="privileged.receptionist@example.test",
                is_superuser=True,
            ),
            format="json",
        )
        invalid_shape = self.client.post(
            self.list_url,
            [],
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(role_assignment.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            superuser_assignment.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            invalid_shape.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertFalse(
            User.objects.filter(
                email="privileged.receptionist@example.test",
            ).exists()
        )

    def test_registration_requires_an_active_receptionist_role(self):
        self.role.is_active = False
        self.role.save(update_fields=["is_active"])

        response = self.client.post(
            self.list_url,
            self.account_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("role", response.data)

    def test_local_no_auth_is_loopback_only_and_production_requires_admin(self):
        remote_response = self.client.get(
            self.list_url,
            REMOTE_ADDR="203.0.113.25",
        )
        self.assertEqual(
            remote_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        admin_role = Role.objects.create(name="Admin", is_active=True)
        admin = User.objects.create_user(
            email="admin.receptionist-test@example.test",
            password="Secure-Admin-Pass!2026",
            first_name="Admin",
            last_name="Tester",
            role=admin_role,
            is_staff=True,
        )
        receptionist = User.objects.create_user(
            email="ordinary.receptionist@example.test",
            password="Secure-User-Pass!2026",
            first_name="Ordinary",
            last_name="Receptionist",
            role=self.role,
        )

        with self.settings(
            DEBUG=False,
            LOCAL_API_TEST_MODE_ENABLED=False,
            RECEPTIONIST_API_TEST_MODE=False,
        ):
            self.client.force_authenticate(user=receptionist)
            denied = self.client.get(self.list_url)
            self.client.force_authenticate(user=admin)
            allowed = self.client.get(self.list_url)

        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)


class PharmacistUserCRUDTests(APITestCase):
    def setUp(self):
        self.pharmacist_role = Role.objects.create(name="Pharmacist", is_active=True)
        self.patient_role = Role.objects.create(name="Patient", is_active=True)

        self.pharmacist = User.objects.create_user(
            email="pharma1@medicare.com",
            password="StrongPassword123!",
            first_name="Alice",
            last_name="Pharma",
            phone="9876543210",
            role=self.pharmacist_role,
        )
        self.patient = User.objects.create_user(
            email="patient1@medicare.com",
            password="StrongPassword123!",
            first_name="Bob",
            last_name="Patient",
            role=self.patient_role,
        )

    def test_pharmacist_registration_requires_admin(self):
        url = reverse("pharmacist-register")
        payload = {
            "email": "newpharma@medicare.com",
            "first_name": "Clara",
            "last_name": "Doe",
            "phone": "9998887776",
            "password": "StrongPassword123!",
        }
        denied = self.client.post(url, payload, format="json")
        self.assertEqual(denied.status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(user=self.patient)
        patient_denied = self.client.post(url, payload, format="json")
        self.assertEqual(patient_denied.status_code, status.HTTP_403_FORBIDDEN)

        admin_role = Role.objects.create(name="Admin", is_active=True)
        admin = User.objects.create_user(
            email="admin-pharmacy@medicare.com",
            password="AdminPassword123!",
            first_name="Admin",
            last_name="Pharmacy",
            role=admin_role,
            is_staff=True,
        )
        self.client.force_authenticate(user=admin)
        response = self.client.post(
            url,
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "Pharmacist")
        created = User.objects.get(email="newpharma@medicare.com")
        self.assertEqual(created.role.name, "Pharmacist")
        self.assertTrue(created.check_password("StrongPassword123!"))

    def test_pharmacist_crud_requires_authentication_and_role(self):
        list_url = reverse("pharmacist-list-create")
        unauth_resp = self.client.get(list_url)
        self.assertEqual(unauth_resp.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.patient)
        forbidden_resp = self.client.get(list_url)
        self.assertEqual(forbidden_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_pharmacist_full_crud(self):
        self.client.force_authenticate(user=self.pharmacist)
        list_url = reverse("pharmacist-list-create")

        create_resp = self.client.post(
            list_url,
            {
                "email": "pharma2@medicare.com",
                "first_name": "David",
                "last_name": "Stone",
                "phone": "9123456789",
                "password": "StrongPassword123!",
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        created_id = create_resp.data["id"]

        list_resp = self.client.get(list_url)
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(list_resp.data["count"], 2)

        detail_url = reverse("pharmacist-detail", kwargs={"pk": created_id})
        retrieve_resp = self.client.get(detail_url)
        self.assertEqual(retrieve_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(retrieve_resp.data["email"], "pharma2@medicare.com")

        patch_resp = self.client.patch(
            detail_url,
            {"phone": "9000000001", "first_name": "Dave"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["first_name"], "Dave")
        self.assertEqual(patch_resp.data["phone"], "9000000001")

        delete_resp = self.client.delete(detail_url)
        self.assertEqual(delete_resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.filter(pk=created_id).exists())

    def test_pharmacist_me_profile_update(self):
        self.client.force_authenticate(user=self.pharmacist)
        me_url = reverse("pharmacist-me")

        resp = self.client.patch(
            me_url,
            {"first_name": "Alicia", "is_active": False},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.pharmacist.refresh_from_db()
        self.assertEqual(self.pharmacist.first_name, "Alicia")
        self.assertTrue(self.pharmacist.is_active)


class MemberOneAdminAPITests(APITestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(name="Admin", is_active=True)
        self.patient_role = Role.objects.create(name="Patient", is_active=True)
        self.admin = User.objects.create_user(
            email="member1-admin@example.test",
            password="Admin-Password-2026!",
            first_name="Member",
            last_name="Admin",
            role=self.admin_role,
            is_staff=True,
        )
        self.patient = User.objects.create_user(
            email="member1-patient@example.test",
            password="Patient-Password-2026!",
            first_name="Test",
            last_name="Patient",
            role=self.patient_role,
        )
        self.client.force_authenticate(user=self.admin)

    def test_patient_is_blocked_from_admin_endpoints(self):
        self.client.force_authenticate(user=self.patient)
        urls = [
            reverse("admin-dashboard"),
            reverse("admin-role-list"),
            reverse("admin-permission-list"),
            reverse("admin-staff-list"),
            reverse("admin-audit-log-list"),
            reverse("department-list-create"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(
                    self.client.get(url).status_code,
                    status.HTTP_403_FORBIDDEN,
                )

    def test_removing_role_permission_blocks_api_immediately(self):
        permission = Permission.objects.create(
            module="departments",
            action="read",
        )
        role = Role.objects.create(name="Department Reader")
        user = User.objects.create_user(
            email="reader@example.test",
            password="Reader-Password-2026!",
            first_name="Role",
            last_name="Reader",
            role=role,
        )
        role_url = reverse("admin-role-detail", kwargs={"pk": role.pk})
        granted = self.client.patch(
            role_url,
            {"permissions": [permission.pk]},
            format="json",
        )
        self.assertEqual(granted.status_code, status.HTTP_200_OK)

        factory = APIRequestFactory()

        def response_for_user():
            request = factory.get("/test/")
            force_authenticate(request, user=user)
            return PermissionProbeView.as_view()(request)

        self.assertEqual(response_for_user().status_code, status.HTTP_200_OK)
        removed = self.client.patch(
            role_url,
            {"permissions": []},
            format="json",
        )
        self.assertEqual(removed.status_code, status.HTTP_200_OK)
        self.assertEqual(response_for_user().status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_manage_roles_and_permission_assignments(self):
        permission = Permission.objects.create(
            module="patients",
            action="view",
            description="View patient records",
        )
        create = self.client.post(
            reverse("admin-role-list"),
            {
                "name": "Records Clerk",
                "description": "Read-only patient access",
                "permissions": [permission.pk],
            },
            format="json",
        )
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        role_id = create.data["id"]
        role = Role.objects.get(pk=role_id)
        self.assertTrue(role.permissions.filter(pk=permission.pk).exists())

        update = self.client.patch(
            reverse("admin-role-detail", kwargs={"pk": role_id}),
            {"permissions": []},
            format="json",
        )
        self.assertEqual(update.status_code, status.HTTP_200_OK)
        self.assertFalse(role.permissions.exists())
        self.assertTrue(
            AuditLog.objects.filter(
                action="role_updated",
                object_id=str(role_id),
            ).exists()
        )
        self.assertIn(
            "permissions_removed",
            AuditLog.objects.get(
                action="role_updated",
                object_id=str(role_id),
            ).changes,
        )
        assign_permissions = self.client.post(
            reverse("admin-role-permissions", kwargs={"pk": role_id}),
            {"permissions": [permission.pk]},
            format="json",
        )
        self.assertEqual(assign_permissions.status_code, status.HTTP_200_OK)
        self.assertTrue(role.permissions.filter(pk=permission.pk).exists())
        self.assertTrue(
            AuditLog.objects.filter(
                action="role_permissions_updated",
                object_id=str(role_id),
            ).exists()
        )

    def test_system_role_cannot_be_deleted_and_user_aliases_are_audited(self):
        call_command("seed_roles", verbosity=0)
        admin_role = Role.objects.get(name="Admin")
        deletion = self.client.delete(
            reverse("admin-role-detail", kwargs={"pk": admin_role.pk}),
        )
        self.assertEqual(deletion.status_code, status.HTTP_403_FORBIDDEN)
        admin_role.refresh_from_db()
        self.assertTrue(admin_role.is_active)

        receptionist_role = Role.objects.get(name="Receptionist")
        doctor_role = Role.objects.get(name="Doctor")
        staff = User.objects.create_user(
            email="user-alias-staff@example.test",
            password="User-Alias-Password-2026!",
            first_name="Alias",
            last_name="Staff",
            role=receptionist_role,
        )
        role_update = self.client.patch(
            reverse("admin-user-role-update", kwargs={"pk": staff.pk}),
            {"role": doctor_role.pk},
            format="json",
        )
        self.assertEqual(role_update.status_code, status.HTTP_200_OK)
        status_update = self.client.patch(
            reverse("admin-user-status-update", kwargs={"pk": staff.pk}),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(status_update.status_code, status.HTTP_200_OK)
        self.assertIn(
            self.patient.pk,
            [row["id"] for row in self.client.get(reverse("admin-user-list")).data["results"]],
        )
        staff.refresh_from_db()
        self.assertEqual(staff.role, doctor_role)
        self.assertFalse(staff.is_active)
        self.assertTrue(
            AuditLog.objects.filter(
                action="staff_role_updated",
                object_id=str(staff.pk),
                changes={"role": {"from": receptionist_role.pk, "to": doctor_role.pk}},
            ).exists()
        )

    def test_admin_can_create_staff_and_deactivate_without_hard_delete(self):
        staff_role = Role.objects.create(name="Receptionist")
        create = self.client.post(
            reverse("admin-staff-list"),
            {
                "email": "staff@example.test",
                "password": "G7!complete-river-harbor-2026",
                "first_name": "Staff",
                "last_name": "Member",
                "role": staff_role.pk,
            },
            format="json",
        )
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        staff_id = create.data["id"]
        staff = User.objects.get(pk=staff_id)
        self.assertTrue(staff.is_staff)
        self.assertTrue(
            staff.check_password("G7!complete-river-harbor-2026")
        )

        deleted = self.client.delete(
            reverse("admin-staff-detail", kwargs={"pk": staff_id}),
        )
        staff.refresh_from_db()
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(staff.is_active)
        self.assertTrue(User.objects.filter(pk=staff_id).exists())
        self.assertTrue(
            AuditLog.objects.filter(
                action="staff_deactivated",
                object_id=str(staff_id),
            ).exists()
        )

    def test_admin_dashboard_reports_paid_revenue_and_department_statistics(self):
        doctor_role = Role.objects.create(name="Doctor")
        department = Department.objects.create(name="Cardiology")
        doctor_user = User.objects.create_user(
            email="doctor@example.test",
            password="Doctor-Password-2026!",
            first_name="Avery",
            last_name="Doctor",
            role=doctor_role,
        )
        doctor = Doctor.objects.create(
            user=doctor_user,
            department=department,
            specialization="Cardiology",
            qualification="MD",
            experience_years=5,
            consultation_fee="150.00",
        )
        patient_user = User.objects.create_user(
            email="dashboard-patient@example.test",
            password="Patient-Password-2026!",
            first_name="Casey",
            last_name="Patient",
            role=self.patient_role,
        )
        patient = PatientProfile.objects.create(
            user=patient_user,
            dob="1990-01-01",
            gender=PatientProfile.Gender.OTHER,
            address="1 Test Road",
            pincode="123456",
            city="Test City",
            district="Test District",
            state="Test State",
            emergency_contact="9876543210",
        )
        today = timezone.localdate()
        appointment = Appointment.objects.create(
            patient=patient,
            doctor=doctor,
            date=today,
            start_time="10:00",
            end_time="10:30",
            token_number=1,
            reason="Consultation",
            status=Appointment.Status.COMPLETED,
            booked_by=patient_user,
        )
        Invoice.objects.create(
            patient=patient,
            appointment=appointment,
            amount="250.00",
            status=Invoice.Status.PAID,
            paid_at=timezone.now(),
        )
        Invoice.objects.create(
            patient=patient,
            amount="900.00",
            status=Invoice.Status.ISSUED,
        )
        Invoice.objects.create(
            patient=patient,
            amount="700.00",
            status=Invoice.Status.PAID,
            paid_at=timezone.now() - timedelta(days=40),
        )

        response = self.client.get(reverse("admin-dashboard"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["patients"]["total"], 1)
        self.assertEqual(response.data["appointments"]["completed"], 1)
        self.assertEqual(response.data["monthly_revenue"]["amount"], "250.00")
        self.assertEqual(
            response.data["department_statistics"][0]["doctor_count"],
            1,
        )
        self.assertEqual(response.data["top_doctors"][0]["id"], doctor.pk)


class AuthenticationAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.patient_role = Role.objects.create(name="Patient", is_active=True)
        self.user = User.objects.create_user(
            email="auth-user@example.test",
            password="Current-Password-2026!",
            first_name="Auth",
            last_name="User",
            role=self.patient_role,
        )

    def test_login_and_refresh_return_jwt_tokens(self):
        login = self.client.post(
            reverse("auth-login"),
            {
                "email": "auth-user@example.test",
                "password": "Current-Password-2026!",
            },
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertIn("access", login.data)
        self.assertIn("refresh", login.data)

        refresh = self.client.post(
            reverse("auth-refresh"),
            {"refresh": login.data["refresh"]},
            format="json",
        )
        self.assertEqual(refresh.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh.data)

    def test_role_specific_login_rejects_users_with_a_different_role(self):
        doctor_role = Role.objects.create(name="Doctor", is_active=True)
        doctor = User.objects.create_user(
            email="role-doctor@example.test",
            password="Doctor-Password-2026!",
            first_name="Role",
            last_name="Doctor",
            role=doctor_role,
        )
        Doctor.objects.create(
            user=doctor,
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=4,
            consultation_fee="100.00",
        )
        patient_login = self.client.post(
            reverse("auth-login-patient"),
            {
                "email": doctor.email,
                "password": "Doctor-Password-2026!",
            },
            format="json",
        )
        doctor_login = self.client.post(
            reverse("auth-login-doctor"),
            {
                "email": doctor.email,
                "password": "Doctor-Password-2026!",
            },
            format="json",
        )

        self.assertEqual(patient_login.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(doctor_login.status_code, status.HTTP_200_OK)

    def test_staff_registration_requires_admin_approval_before_login(self):
        doctor_role = Role.objects.create(name="Doctor", is_active=True)
        registration = self.client.post(
            reverse("auth-register-doctor"),
            {
                "email": "pending-doctor@example.test",
                "password": "Pending-Doctor-Password-2026!",
                "first_name": "Pending",
                "last_name": "Doctor",
                "specialization": "General Medicine",
                "qualification": "MBBS",
                "experience_years": 2,
                "consultation_fee": "120.00",
            },
            format="json",
        )

        self.assertEqual(registration.status_code, status.HTTP_201_CREATED)
        self.assertEqual(registration.data["role"], "Doctor")
        self.assertEqual(
            registration.data["registration_status"],
            User.RegistrationStatus.PENDING,
        )
        pending_user = User.objects.get(email="pending-doctor@example.test")
        self.assertFalse(pending_user.is_active)
        self.assertFalse(pending_user.is_staff)
        self.assertEqual(pending_user.role, doctor_role)
        self.assertFalse(pending_user.doctor_profile.is_available)
        self.assertEqual(
            pending_user.doctor_profile.specialization,
            "General Medicine",
        )

        pending_login = self.client.post(
            reverse("auth-login-doctor"),
            {
                "email": pending_user.email,
                "password": "Pending-Doctor-Password-2026!",
            },
            format="json",
        )
        self.assertEqual(pending_login.status_code, status.HTTP_401_UNAUTHORIZED)

        admin_role = Role.objects.create(name="Admin", is_active=True)
        admin = User.objects.create_user(
            email="registration-admin@example.test",
            password="Registration-Admin-Password-2026!",
            first_name="Review",
            last_name="Admin",
            role=admin_role,
            is_staff=True,
        )
        self.client.force_authenticate(user=admin)
        pending = self.client.get(
            reverse("admin-pending-staff-registrations"),
        )
        self.assertEqual(pending.status_code, status.HTTP_200_OK)
        self.assertEqual(pending.data["count"], 1)

        approval = self.client.post(
            reverse(
                "admin-staff-registration-approve",
                kwargs={"pk": pending_user.pk},
            ),
            {},
            format="json",
        )
        self.assertEqual(approval.status_code, status.HTTP_200_OK)
        pending_user.refresh_from_db()
        self.assertTrue(pending_user.is_active)
        self.assertFalse(pending_user.is_staff)
        self.assertTrue(pending_user.doctor_profile.is_available)
        self.assertEqual(
            pending_user.registration_status,
            User.RegistrationStatus.APPROVED,
        )

        self.client.force_authenticate(user=None)
        approved_login = self.client.post(
            reverse("auth-login-doctor"),
            {
                "email": pending_user.email,
                "password": "Pending-Doctor-Password-2026!",
            },
            format="json",
        )
        self.assertEqual(approved_login.status_code, status.HTTP_200_OK)

    def test_admin_can_login_without_staff_registration_approval(self):
        admin_role = Role.objects.create(name="Admin", is_active=True)
        admin = User.objects.create_user(
            email="direct-admin@example.test",
            password="Direct-Admin-Password-2026!",
            first_name="Direct",
            last_name="Admin",
            role=admin_role,
            is_staff=True,
        )

        response = self.client.post(
            reverse("auth-login-admin"),
            {
                "email": admin.email,
                "password": "Direct-Admin-Password-2026!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AccessToken(response.data["access"])["user_id"],
            str(admin.pk),
        )

    def test_staff_self_registration_cannot_choose_admin_role(self):
        Role.objects.create(name="Pharmacist", is_active=True)
        response = self.client.post(
            reverse("auth-register-pharmacist"),
            {
                "email": "self-selected-admin@example.test",
                "password": "Secure-Pharmacist-Password-2026!",
                "first_name": "Self",
                "last_name": "Selected",
                "role": "Admin",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            User.objects.filter(
                email="self-selected-admin@example.test",
            ).exists()
        )

    def test_admin_can_reject_pending_staff_registration(self):
        pharmacist_role = Role.objects.create(
            name="Pharmacist",
            is_active=True,
        )
        registration = self.client.post(
            reverse("auth-register-pharmacist"),
            {
                "email": "rejected-pharmacist@example.test",
                "password": "Rejected-Pharmacist-Password-2026!",
                "first_name": "Rejected",
                "last_name": "Pharmacist",
            },
            format="json",
        )
        self.assertEqual(registration.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email="rejected-pharmacist@example.test")
        self.assertEqual(user.role, pharmacist_role)

        admin_role = Role.objects.create(name="Admin", is_active=True)
        admin = User.objects.create_user(
            email="rejection-admin@example.test",
            password="Rejection-Admin-Password-2026!",
            first_name="Review",
            last_name="Admin",
            role=admin_role,
            is_staff=True,
        )
        self.client.force_authenticate(user=admin)
        rejection = self.client.post(
            reverse(
                "admin-staff-registration-reject",
                kwargs={"pk": user.pk},
            ),
            {},
            format="json",
        )
        self.assertEqual(rejection.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(
            user.registration_status,
            User.RegistrationStatus.REJECTED,
        )
        self.assertFalse(user.is_active)

        self.client.force_authenticate(user=None)
        login = self.client.post(
            reverse("auth-login-pharmacist"),
            {
                "email": user.email,
                "password": "Rejected-Pharmacist-Password-2026!",
            },
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_staff_only_accesses_role_authorized_endpoints(self):
        pharmacist_role = Role.objects.create(
            name="Pharmacist",
            is_active=True,
        )
        pharmacist = User.objects.create_user(
            email="pharmacist-duty@example.test",
            password="Pharmacist-Duty-Password-2026!",
            first_name="Pharmacy",
            last_name="Staff",
            role=pharmacist_role,
        )
        login = self.client.post(
            reverse("auth-login-pharmacist"),
            {
                "email": pharmacist.email,
                "password": "Pharmacist-Duty-Password-2026!",
            },
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AccessToken(login.data["access"])["user_id"],
            str(pharmacist.pk),
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login.data['access']}",
        )

        pharmacy_access = self.client.get(reverse("medicine-list-create"))
        admin_access = self.client.get(reverse("admin-dashboard"))

        self.assertEqual(pharmacy_access.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_access.status_code, status.HTTP_403_FORBIDDEN)

    def test_login_endpoint_applies_scoped_throttle(self):
        cache.clear()
        self.addCleanup(cache.clear)
        responses = [
            self.client.post(
                reverse("auth-login"),
                {
                    "email": "auth-user@example.test",
                    "password": "wrong-password",
                },
                format="json",
            )
            for _ in range(6)
        ]

        self.assertTrue(
            all(
                response.status_code == status.HTTP_401_UNAUTHORIZED
                for response in responses[:5]
            )
        )
        self.assertEqual(
            responses[5].status_code,
            status.HTTP_429_TOO_MANY_REQUESTS,
        )

    def test_logout_blacklists_only_the_authenticated_users_refresh_token(self):
        own_token = RefreshToken.for_user(self.user)
        response = self.client.post(
            reverse("auth-logout"),
            {"refresh": str(own_token)},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {str(own_token.access_token)}",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            BlacklistedToken.objects.filter(token__jti=own_token["jti"]).exists()
        )

    def test_profile_update_and_password_change(self):
        self.client.force_authenticate(user=self.user)
        profile = self.client.patch(
            reverse("profile"),
            {"first_name": "Updated", "phone": "9876543210"},
            format="json",
        )
        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        self.assertEqual(profile.data["first_name"], "Updated")
        self.assertEqual(
            self.client.get(reverse("auth-profile")).status_code,
            status.HTTP_200_OK,
        )

        password = self.client.post(
            reverse("auth-change-password"),
            {
                "old_password": "Current-Password-2026!",
                "new_password": "New-Password-2026!",
            },
            format="json",
        )
        self.assertEqual(password.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-Password-2026!"))
