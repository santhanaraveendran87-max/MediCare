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

    def test_public_pharmacist_registration(self):
        Role.objects.all().delete()
        url = reverse("pharmacist-register")
        response = self.client.post(
            url,
            {
                "email": "newpharma@medicare.com",
                "first_name": "Clara",
                "last_name": "Doe",
                "phone": "9998887776",
                "password": "StrongPassword123!",
            },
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
