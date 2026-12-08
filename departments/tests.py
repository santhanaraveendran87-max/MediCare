from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import AuditLog, Role, User
from .models import Department


class DepartmentAPITests(APITestCase):
    def setUp(self):
        admin_role = Role.objects.create(name="Admin")
        self.admin = User.objects.create_user(
            email="department-admin@example.test",
            password="Admin-Password-2026!",
            first_name="Department",
            last_name="Admin",
            role=admin_role,
            is_staff=True,
        )
        patient_role = Role.objects.create(name="Patient")
        self.patient = User.objects.create_user(
            email="department-patient@example.test",
            password="Patient-Password-2026!",
            first_name="Department",
            last_name="Patient",
            role=patient_role,
        )
        self.list_url = reverse("department-list-create")

    def test_patient_cannot_manage_departments(self):
        self.client.force_authenticate(user=self.patient)
        response = self.client.post(
            self.list_url,
            {"name": "Neurology"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_update_and_deactivate_department(self):
        self.client.force_authenticate(user=self.admin)
        created = self.client.post(
            self.list_url,
            {"name": "  Neurology  ", "description": "Brain and nerves"},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["name"], "Neurology")
        department_id = created.data["id"]
        detail_url = reverse("department-detail", args=[department_id])

        updated = self.client.patch(
            detail_url,
            {"description": "Neurology and related care"},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)

        deleted = self.client.delete(detail_url)
        department = Department.objects.get(pk=department_id)
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(department.is_active)
        self.assertTrue(
            AuditLog.objects.filter(
                action="department_deactivated",
                object_id=str(department_id),
            ).exists()
        )
