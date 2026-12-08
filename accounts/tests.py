from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Role, User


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
