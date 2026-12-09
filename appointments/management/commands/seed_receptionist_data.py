from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import Permission, Role, User
from accounts.role_permissions import RECEPTIONIST_PERMISSIONS
from appointments.models import Appointment
from departments.models import Department
from doctors.models import Doctor, DoctorLeave, DoctorSchedule
from patients.models import PatientProfile


class Command(BaseCommand):
    help = (
        "Create idempotent synthetic receptionist, patient, doctor, "
        "schedule, leave, and appointment data in the isolated local DB."
    )

    def handle(self, *args, **options):
        if (
            not settings.DEBUG
            or not settings.LOCAL_API_TEST_MODE_ENABLED
            or not settings.RECEPTIONIST_API_TEST_MODE
        ):
            raise CommandError(
                "Enable the isolated local database and "
                "RECEPTIONIST_API_TEST_MODE before seeding."
            )

        try:
            with transaction.atomic():
                receptionist_role = self._get_active_role("Receptionist")
                self._validate_receptionist_permissions(receptionist_role)
                self._assign_receptionist_permissions(receptionist_role)
                patient_role = self._get_active_role("Patient")
                doctor_role = self._get_active_role("Doctor")

                receptionist = self._get_user(
                    email=settings.RECEPTIONIST_DEV_EMAIL,
                    first_name="Local Development",
                    last_name="Receptionist",
                    role=receptionist_role,
                    require_unusable_password=True,
                )
                patients = self._get_patients(patient_role)
                doctors = self._get_doctors(doctor_role)
                self._get_schedules_and_leaves(doctors)
                self._get_appointments(receptionist, patients, doctors)
        except IntegrityError as error:
            raise CommandError(
                "Seed data conflicted with existing records; no records "
                "were changed. Inspect the conflicting test data."
            ) from error

        self.stdout.write(self.style.SUCCESS(
            "Receptionist test data is ready: "
            f"receptionist={receptionist.pk}, "
            f"patients={len(patients)}, doctors={len(doctors)}, "
            "today's queue and overdue no-show examples are ready."
        ))

    @staticmethod
    def _get_active_role(name):
        role = Role.objects.filter(name__iexact=name).first()
        if role is None:
            role = Role.objects.create(name=name, is_active=True)
        if not role.is_active:
            raise CommandError(f"The existing {name} role is inactive.")
        return role

    @staticmethod
    def _validate_receptionist_permissions(role):
        assigned = set(role.permissions.values_list("module", "action"))
        unexpected = assigned.difference(RECEPTIONIST_PERMISSIONS)
        if unexpected:
            assignments = ", ".join(
                f"{module}.{action}"
                for module, action in sorted(unexpected)
            )
            raise CommandError(
                "The Receptionist role has permissions outside the local "
                f"least-privilege allowlist: {assignments}. Remove them from "
                "the isolated test role before seeding."
            )

    @staticmethod
    def _assign_receptionist_permissions(role):
        permissions = []
        for module, action in RECEPTIONIST_PERMISSIONS:
            permission, _ = Permission.objects.get_or_create(
                module=module,
                action=action,
                defaults={
                    "description": (
                        f"Local receptionist {module} {action} access."
                    ),
                },
            )
            permissions.append(permission)
        role.permissions.add(*permissions)

    @staticmethod
    def _get_user(
        *,
        email,
        first_name,
        last_name,
        role,
        phone="",
        require_unusable_password=False,
    ):
        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "first_name": first_name,
                "last_name": last_name,
                "phone": phone,
                "role": role,
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        elif (
            not user.is_active
            or user.role_id != role.pk
            or user.is_staff
            or user.is_superuser
            or (
                require_unusable_password
                and user.has_usable_password()
            )
        ):
            raise CommandError(
                f"Existing synthetic account {email} is not safe to reuse."
            )
        return user

    def _get_patients(self, role):
        patients = []
        for number in range(1, 6):
            user = self._get_user(
                email=f"receptionist.patient.{number}@example.test",
                first_name=f"Demo Patient {number}",
                last_name="Receptionist Test",
                phone=f"98765010{number:02d}",
                role=role,
            )
            patient, _ = PatientProfile.objects.get_or_create(
                user=user,
                defaults={
                    "dob": timezone.localdate() - timedelta(days=365 * 30),
                    "gender": PatientProfile.Gender.OTHER,
                    "address": f"{number} Synthetic Test Street",
                    "pincode": "600001",
                    "city": "Chennai",
                    "district": "Chennai",
                    "state": "Tamil Nadu",
                    "emergency_contact": f"98765020{number:02d}",
                    "allergies": "",
                },
            )
            patients.append(patient)
        return patients

    def _get_doctors(self, role):
        doctors = []
        profiles = (
            ("Aarav", "Nair", "General Medicine", "MBBS"),
            ("Diya", "Menon", "Cardiology", "MBBS, MD"),
            ("Ishan", "Rao", "Dermatology", "MBBS, DDVL"),
        )
        for number, (first_name, last_name, speciality, qualification) in enumerate(
            profiles,
            start=1,
        ):
            department, _ = Department.objects.get_or_create(
                name=speciality,
                defaults={
                    "description": (
                        f"{speciality} department for local test data."
                    ),
                },
            )
            if not department.is_active:
                raise CommandError(
                    f"The {speciality} department is inactive."
                )
            user = self._get_user(
                email=f"receptionist.doctor.{number}@example.test",
                first_name=first_name,
                last_name=last_name,
                phone=f"98765030{number:02d}",
                role=role,
            )
            doctor, _ = Doctor.objects.get_or_create(
                user=user,
                defaults={
                    "department": department,
                    "specialization": speciality,
                    "qualification": qualification,
                    "experience_years": 5 + number,
                    "consultation_fee": f"{400 + number * 100}.00",
                    "is_available": True,
                },
            )
            if doctor.department_id is None:
                doctor.department = department
                doctor.save(update_fields=["department"])
            elif not doctor.department.is_active:
                raise CommandError(
                    f"Synthetic doctor {user.email} belongs to an inactive department."
                )
            if not doctor.is_available or not doctor.user.is_active:
                raise CommandError(
                    f"Synthetic doctor {user.email} is not available."
                )
            doctors.append(doctor)
        return doctors

    @staticmethod
    def _get_schedules_and_leaves(doctors):
        leave_date = timezone.localdate() + timedelta(days=14)
        for doctor in doctors:
            for day in range(7):
                DoctorSchedule.objects.get_or_create(
                    doctor=doctor,
                    day_of_week=day,
                    defaults={
                        "start_time": time(9, 0),
                        "end_time": time(17, 0),
                        "slot_duration": 30,
                        "is_active": True,
                    },
                )
            DoctorLeave.objects.get_or_create(
                doctor=doctor,
                leave_date=leave_date,
                defaults={"reason": "Synthetic receptionist test leave."},
            )

    @staticmethod
    def _get_appointments(receptionist, patients, doctors):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        examples = (
            (0, 0, time(9, 0), Appointment.Status.BOOKED, 1),
            (0, 1, time(9, 30), Appointment.Status.CHECKED_IN, 2),
            (1, 2, time(10, 0), Appointment.Status.IN_CONSULTATION, 1),
            (1, 3, time(10, 30), Appointment.Status.COMPLETED, 2),
            (2, 4, time(11, 0), Appointment.Status.CANCELLED, 1),
            (2, 0, time(11, 30), Appointment.Status.NO_SHOW, 2),
        )
        for doctor_index, patient_index, start_time, status, token in examples:
            end_time = (
                datetime.combine(today, start_time)
                + timedelta(minutes=30)
            ).time()
            Appointment.objects.get_or_create(
                doctor=doctors[doctor_index],
                date=today,
                token_number=token,
                defaults={
                    "patient": patients[patient_index],
                    "start_time": start_time,
                    "end_time": end_time,
                    "reason": "Synthetic receptionist workflow test.",
                    "status": status,
                    "booked_by": receptionist,
                },
            )
        overdue_examples = (
            (0, 2, time(9, 0)),
            (1, 3, time(9, 30)),
            (2, 4, time(10, 0)),
        )
        for doctor_index, patient_index, start_time in overdue_examples:
            end_time = (
                datetime.combine(yesterday, start_time)
                + timedelta(minutes=30)
            ).time()
            Appointment.objects.get_or_create(
                doctor=doctors[doctor_index],
                date=yesterday,
                token_number=1,
                defaults={
                    "patient": patients[patient_index],
                    "start_time": start_time,
                    "end_time": end_time,
                    "reason": "Synthetic overdue no-show test.",
                    "status": Appointment.Status.BOOKED,
                    "booked_by": receptionist,
                },
            )
