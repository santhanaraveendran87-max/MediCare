from django.test import TestCase
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken
from django.urls import reverse
from rest_framework.test import APITestCase
from accounts.models import Permission, Role, User
from accounts.permissions import HasRolePermission
from accounts.views import LogoutView


class PermissionProbeView(APIView):
    permission_classes = [HasRolePermission]
    required_permissions = {
        "GET": ("patients", "read"),
    }

    def get(self, request):
        return Response({"ok": True})


class HasRolePermissionTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.role = Role.objects.create(name="Patient")
        self.user = User.objects.create_user(
            email="patient@example.com",
            password="test-password",
            role=self.role,
        )

    def get_response(self, user):
        request = self.factory.get("/test/")
        force_authenticate(request, user=user)
        return PermissionProbeView.as_view()(request)

    def test_allows_user_with_matching_role_permission(self):
        permission = Permission.objects.create(
            module="patients",
            action="read",
        )
        self.role.permissions.add(permission)

        response = self.get_response(self.user)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_denies_user_without_matching_permission(self):
        response = self.get_response(self.user)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_denies_user_with_inactive_role(self):
        permission = Permission.objects.create(
            module="patients",
            action="read",
        )
        self.role.permissions.add(permission)
        self.role.is_active = False
        self.role.save()

        response = self.get_response(self.user)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class LogoutTokenTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = User.objects.create_user(
            email="user@example.com",
            password="test-password",
        )
        self.other_user = User.objects.create_user(
            email="other@example.com",
            password="test-password",
        )

    def logout(self, user, refresh_token):
        request = self.factory.post(
            "/api/auth/logout/",
            {"refresh": str(refresh_token)},
            format="json",
        )
        force_authenticate(request, user=user)
        return LogoutView.as_view()(request)

    def test_user_cannot_blacklist_another_users_refresh_token(self):
        refresh = RefreshToken.for_user(self.other_user)

        response = self.logout(self.user, refresh)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()
        )

    def test_user_can_blacklist_own_refresh_token(self):
        refresh = RefreshToken.for_user(self.user)

        response = self.logout(self.user, refresh)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()
        )

class AdminStaffManagementTests(APITestCase):
    def setUp(self):
        admin_role = Role.objects.create(name="Admin")
        self.staff_role = Role.objects.create(name="Doctor")

        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="Admin!Pass12345",
            role=admin_role,
            is_staff=True,
        )
        self.client.force_authenticate(user=self.admin)

    def test_admin_can_create_staff(self):
        response = self.client.post(
            reverse("staff-list"),
            {
                "email": "doctor@example.com",
                "password": "Doctor!Pass12345",
                "first_name": "Ava",
                "last_name": "Doctor",
                "role": self.staff_role.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        staff = User.objects.get(email="doctor@example.com")
        self.assertTrue(staff.is_staff)
        self.assertTrue(staff.check_password("Doctor!Pass12345"))

    def test_non_admin_staff_cannot_manage_staff(self):
        doctor = User.objects.create_user(
            email="other-doctor@example.com",
            password="Doctor!Pass12345",
            role=self.staff_role,
            is_staff=True,
        )
        self.client.force_authenticate(user=doctor)

        response = self.client.get(reverse("staff-list"))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_deactivates_staff_account(self):
        staff = User.objects.create_user(
            email="staff@example.com",
            password="Staff!Pass12345",
            role=self.staff_role,
            is_staff=True,
        )

        response = self.client.delete(
            reverse("staff-detail", kwargs={"pk": staff.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)