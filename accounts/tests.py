from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Role, User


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
