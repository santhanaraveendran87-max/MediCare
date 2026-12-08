# MediCare

MediCare is a Django REST Framework backend for multi-department clinic
operations. It includes account administration, patients, doctors, appointments,
reviews, pharmacy inventory, and medication dispensing.

## Administration, authentication and security

- Role-specific JWT login: `POST /api/auth/login/patient/`,
  `POST /api/auth/login/doctor/`, `POST /api/auth/login/receptionist/`,
  `POST /api/auth/login/lab-technician/`,
  `POST /api/auth/login/pharmacist/`, or `POST /api/auth/login/admin/`.
  Each endpoint rejects accounts assigned to another role. The legacy
  `POST /api/auth/login/` and `/api/token/` routes remain available.
- Patient registration creates the account and patient profile together at
  `POST /api/auth/register/patient/` (legacy alias:
  `POST /api/auth/register/`). Doctor, Receptionist, Lab Technician, and
  Pharmacist self-registration are available at:
  - `POST /api/auth/register/doctor/`
  - `POST /api/auth/register/receptionist/`
  - `POST /api/auth/register/lab-technician/`
  - `POST /api/auth/register/pharmacist/`
  Staff accounts are inactive and cannot log in until an Admin approves them.
  Doctor registration also requires professional profile details, which
  remain unavailable until approval. Admin accounts cannot self-register;
  bootstrap them with `createsuperuser` or have an existing Admin create the
  account.
- Admin registration review: `GET /api/admin/staff-registrations/`,
  `POST /api/admin/staff-registrations/{id}/approve/`, or
  `POST /api/admin/staff-registrations/{id}/reject/`.
- Current-user profile: `GET`, `PUT`, or `PATCH /api/auth/profile/`;
  password change: `POST /api/auth/change-password/`.
- Admin staff management: `/api/admin/staff/` and `/api/admin/staff/{id}/`.
  Deleting staff deactivates the account.
- Role CRUD: `/api/admin/roles/` and `/api/admin/roles/{id}/`.
  Set the `permissions` field to permission IDs to replace a role's grants.
- Permission CRUD: `/api/admin/permissions/` and
  `/api/admin/permissions/{id}/`.
- Department CRUD: `/api/departments/` and `/api/departments/{id}/`.
  Deleting a department deactivates it; doctor profiles can optionally be
  assigned to an active department.
- Admin dashboard: `GET /api/admin/dashboard/`; optionally select a month with
  `?month=YYYY-MM`. It returns patient and appointment counts, department
  statistics, and the five doctors with the most completed appointments for
  that month. Monthly revenue sums invoices marked paid with a `paid_at`
  timestamp in that month.
- Audit log: `GET /api/admin/audit-logs/`. The API is read-only and restricted
  to admin staff. Authentication and administrative changes are recorded
  without storing password values.
- Swagger UI: `/api/docs/`; ReDoc: `/api/redoc/`; OpenAPI schema:
  `/api/schema/`.

Admin APIs require an authenticated Django staff account with an active
`Admin` role, or a Django superuser. Role permissions are checked from the
database on each request, so removing a permission takes effect immediately.
Approval status, account activation, and active role are also checked before
role-protected APIs are accessible. Assign only the permissions needed for a
staff role's duties.
Default REST throttles are 100 anonymous requests/hour and 1,000 authenticated
requests/hour; login is limited to 5 attempts/minute. Configure a shared cache
for consistent limits across multiple production workers.

Invoices are currently managed through Django Admin; the dashboard counts paid
invoice totals, not appointment fees or issued/unpaid invoices. This project
does not yet implement a full payment-processing workflow.

## Local receptionist API testing

The receptionist test mode is restricted to `DEBUG=True`, a loopback database
host, a dedicated local database whose name matches
`LOCAL_API_TEST_DATABASE_NAME` and contains `test`, `dev`, or `local`, and
requests made from a loopback client to a loopback host. Do not enable this
mode in a shared or production environment.

If `.env` already exists, preserve it and edit only the required local values.
Never commit `.env` or use real patient information for API testing. Set
`RECEPTIONIST_API_TEST_MODE=True` and use the local database settings shown in
`.env.example`. Keep the other development bypass flags disabled unless they
are separately needed.

Use the project's virtual environment executable to seed synthetic data and
start the server on loopback:

```powershell
.\venv\Scripts\python.exe manage.py seed_receptionist_data
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

The seed command is idempotent. It creates a non-staff, non-superuser local
Receptionist account with an unusable password, synthetic patient and doctor
profiles, weekly doctor schedules, future doctor leave dates, today's queue
examples, and overdue appointments for no-show testing. It never removes or
overwrites existing account, profile, schedule, leave, or appointment records.
It refuses to run when the local database gates
are disabled or the Receptionist role has permissions outside the
least-privilege testing allowlist.

Import `MediCare_Receptionist_Local.postman_collection.json` and choose
**Authorization → No Auth**. The collection's base URL defaults to
`http://127.0.0.1:8000`. Run the list patients/doctors and available slots
requests before dependent booking requests; they set IDs and an available slot
in collection variables. The receptionist can manage patients and appointments
and read doctor/schedule/leave information. Doctor account creation and
schedule/leave changes are intentionally not available to the receptionist.

### Receptionist account CRUD

The receptionist account endpoints are `GET` and `POST /api/receptionists/`
and `GET`, `PUT`, `PATCH`, and `DELETE /api/receptionists/{id}/`. Run
`manage.py seed_roles` first so the active Receptionist role exists. Registration
requires `first_name`, `last_name`, `email`, `phone`, and `password`; the role
is assigned by the server, and staff/superuser privileges cannot be set.
`DELETE` deactivates the account rather than permanently deleting it. Local
No Auth is allowed only under the loopback/isolated-database gate; outside that
mode, only admin staff can manage receptionist accounts.

### Current integration boundaries

- The receptionist dashboard does not yet include invoice/payment details;
  monthly revenue is available from the admin dashboard using paid invoices.
- The notifications app does not yet provide a notification service.
- Consultation records and lab orders/results are not yet implemented. The
  prescriptions app currently provides external drug lookup; pharmacy
  prescriptions are inventory/dispensing records.
- Pincode lookup depends on the configured India Post API. A `503` indicates
  the provider request failed or returned an invalid response; it is not
  reported as a successful lookup.
