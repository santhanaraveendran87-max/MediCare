# MediCare Integration Status

## Implemented

- Django REST Framework project configuration, PostgreSQL environment settings,
  JWT authentication, Swagger UI, ReDoc, and OpenAPI schema.
- Custom email-based user model, patient self-registration with atomic patient
  profile creation, role and permission models, admin staff APIs, and current
  user profile/password endpoints.
- Role-specific login endpoints for Patient, Doctor, Receptionist,
  Lab Technician, Pharmacist, and Admin. Non-admin staff can self-register,
  but remain inactive until an Admin approves or rejects the application.
  Admin accounts remain restricted to an existing Admin or deployment
  bootstrap account.
- Database-backed role permission assignment, admin-only department CRUD,
  department assignment on doctor profiles, audit logging, and an admin
  dashboard.
- Patient, doctor, appointment, review, laboratory-test catalogue, OpenFDA
  drug lookup, pharmacy inventory, stock transactions, expiry alerts, and
  prescription dispensing APIs.
- Request throttling: 5 login attempts/minute, 100 anonymous requests/hour,
  and 1,000 authenticated requests/hour.
- Paid-invoice revenue reporting for the selected dashboard month. Invoice
  records are currently managed through Django Admin; no payment processor is
  integrated.

## Remaining product work

- Consultation records and clinical notes linked to appointments.
- Clinical prescription creation linked to consultations, patients, and
  doctors, integrated with pharmacy dispensing records.
- Lab orders, technician assignment, results, and report delivery.
- Notification service and delivery integrations.
- Full invoice/payment APIs and payment processing if required.
- Production deployment, shared cache for distributed throttling, and
  operational monitoring.

## Security and behavior

- Admin APIs require Django staff status with an active Admin role, or a
  superuser.
- Patients cannot access administration endpoints.
- Login endpoints enforce the requested account role; pending or rejected staff
  cannot authenticate or access role-protected APIs.
- Staff accounts receive only their role's access through explicit role
  permissions; registration cannot select a different role or Admin.
- Role grants are checked from the database for every request; removing a
  permission takes effect immediately.
- Staff and departments are deactivated rather than hard-deleted through
  their APIs.
- Password values and patient medical details are not written to audit logs.
- Staff self-registration assigns a fixed role and remains inactive until
  admin approval; no public Admin registration or role selection is allowed.

## Validation

- Full Django test suite: 177 tests passed.
- Django system check: no issues.
- Migration check: no model changes pending migrations.
- OpenAPI schema: regenerate with
  `python manage.py spectacular --file CLINICAL_OPENAPI.yaml` after API changes.
