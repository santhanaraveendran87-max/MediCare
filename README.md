# MediCare

MediCare is a Django REST Framework backend for multi-department clinic
operations. It includes account administration, patients, doctors, appointments,
consultations, prescriptions, laboratory orders and reports, pharmacy inventory
and dispensing, invoices, and notifications.

## Local setup

Use Python and PostgreSQL versions compatible with the pinned packages in
`requirements.txt`.

1. Create and activate a virtual environment, then install dependencies:

   ```powershell
   py -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env`. Replace `SECRET_KEY`, set the PostgreSQL
   database name, user, and password, and keep `.env` private. The example uses
   the console email backend so notification messages are printed locally
   rather than sent. Configure `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`,
   `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, and
   `DEFAULT_FROM_EMAIL` to deliver email through an SMTP provider.

3. Create the configured PostgreSQL database and initialize the project:

   ```powershell
   python manage.py migrate
   python manage.py seed_roles
   python manage.py createsuperuser
   python manage.py runserver 127.0.0.1:8000
   ```

   `seed_roles` creates the predefined role and permission records. The
   superuser can access the admin APIs and Django Admin.

4. Open `/api/docs/` for Swagger UI, `/api/redoc/` for ReDoc, or
   `/api/schema/` for the OpenAPI schema. The checked-in schema is
   `CLINICAL_OPENAPI.yaml`.

Never commit `.env` or use real patient information in development and tests.

## Data model overview

```mermaid
erDiagram
    ROLE ||--o{ USER : assigns
    USER ||--o| PATIENT_PROFILE : has
    USER ||--o| DOCTOR : has
    DEPARTMENT ||--o{ DOCTOR : groups
    DOCTOR ||--o{ DOCTOR_SCHEDULE : schedules
    DOCTOR ||--o{ DOCTOR_LEAVE : records
    PATIENT_PROFILE ||--o{ APPOINTMENT : books
    DOCTOR ||--o{ APPOINTMENT : attends
    APPOINTMENT ||--o| CONSULTATION : creates
    CONSULTATION ||--o{ LAB_ORDER : requests
    LAB_TEST ||--o{ LAB_ORDER : fulfills
    CONSULTATION ||--o| CLINICAL_PRESCRIPTION : prescribes
    CLINICAL_PRESCRIPTION ||--|| PHARMACY_PRESCRIPTION : links
    PHARMACY_PRESCRIPTION ||--o{ PRESCRIPTION_ITEM : contains
    MEDICINE ||--o{ PRESCRIPTION_ITEM : dispensed_as
    APPOINTMENT ||--o{ INVOICE : billed_by
    PHARMACY_PRESCRIPTION ||--o{ INVOICE : billed_by
    INVOICE ||--o{ INVOICE_ITEM : itemizes
    INVOICE ||--o{ PAYMENT : receives
    USER ||--o{ NOTIFICATION : receives
    LAB_ORDER ||--o{ NOTIFICATION : relates_to
```

## Role access overview

Role-protected endpoints require an active, approved account. Staff access is
controlled by active role permissions; API administrators require an Admin
role and Django staff status, or a superuser.

| Role | Main API workflows |
| --- | --- |
| Patient | Own profile, appointments, medical history, lab orders/reports, notifications |
| Doctor | Own dashboard/schedule, assigned appointments, consultations, prescriptions, lab orders |
| Receptionist | Patient registration, appointment queue/check-in, billing, notifications |
| Lab Technician | Lab order status, report upload/download, test catalogue permissions |
| Pharmacist | Inventory/stock, pharmacist dashboard, prescription dispensing, invoices/payments |
| Admin | Staff/role/permission/department management, audit logs, admin dashboard |

Use `/api/docs/` and the role permission records for the complete operation-level
access rules.

### Endpoint access matrix

All protected routes require an active, approved account. Record-level access is
limited to the patient's own records or the doctor's assigned records unless an
admin or an explicitly granted staff permission allows broader access.

| Endpoint(s) | Roles |
| --- | --- |
| `POST /api/auth/register/`, `POST /api/auth/login/` | Public (registration creates Patient accounts) |
| `POST /api/auth/refresh/`, `POST /api/auth/logout/`, `GET/PUT/PATCH /api/profile/`, `POST /api/auth/change-password/` | Authenticated account owner |
| `/api/admin/roles/`, `/api/admin/roles/{id}/`, `/api/admin/roles/{id}/permissions/`, `/api/admin/permissions/` | Admin |
| `/api/admin/users/`, `/api/admin/users/{id}/role/`, `/api/admin/users/{id}/status/`, `/api/admin/staff/`, `/api/admin/staff/{id}/` | Admin |
| `/api/admin/staff-registrations/` and its `approve/` and `reject/` actions | Admin |
| `/api/admin/audit-logs/`, `/api/admin/dashboard/`, `/api/dashboard/admin/` | Admin |
| `/api/departments/`, `/api/departments/{id}/` | Admin |
| `GET /api/doctors/`, `GET /api/doctors/{id}/` | Public read |
| `/api/doctors/{id}/slots/`, `/api/doctors/{id}/reviews/` | Authenticated active account |
| `/api/doctors/me/schedule/`, `/api/doctors/me/schedule/{id}/`, `/api/doctors/me/leaves/`, `/api/doctors/me/leaves/{id}/`, `/api/dashboard/doctor/` | Doctor (own profile) |
| `/api/patients/`, `/api/patients/{id}/` | Patient (own profile); Receptionist/Admin by permission |
| `/api/patients/{id}/history/` | Patient (self); Doctor (assigned patients); Admin |
| `/api/appointments/`, `/api/appointments/{id}/`, cancel and reschedule actions | Patient (own); Receptionist by permission; Doctor (assigned/read) |
| `/api/appointments/{id}/status/`, `/api/queue/today/`, `/api/dashboard/receptionist/` | Doctor/Receptionist by permission |
| `/api/appointments/{id}/review/` | Patient (own completed appointment) |
| `/api/appointments/{id}/consultation/`, `/api/consultations/{id}/`, `/api/consultations/{id}/prescription/` | Doctor (assigned appointment) |
| `/api/prescriptions/`, `/api/prescriptions/{id}/`, `/api/drugs/lookup/` | Doctor |
| `/api/patients/{id}/prescriptions/` | Patient (self); Doctor (assigned patient) |
| `/api/consultations/{id}/lab-orders/`, `/api/lab-orders/`, status and report actions, `/api/lab-tests/` | Doctor, Lab Technician, Patient (own read/report) by permission |
| `/api/medicines/`, `/api/medicines/{id}/`, `/api/pharmacy/medicines/{id}/stock/`, `/api/pharmacy/stock-transactions/` | Pharmacist/Admin |
| `/api/pharmacy/prescriptions/`, pending/detail/dispense actions, `/api/pharmacy/alerts/`, `/api/dashboard/pharmacist/` | Pharmacist (Admin for inventory alerts) |
| `/api/appointments/{id}/invoice/`, `/api/invoices/`, `/api/invoices/{id}/`, `/api/invoices/{id}/pay/` | Receptionist/Pharmacist by billing permission; Patient (own invoice read) |
| `/api/notifications/`, unread count, read and read-all actions | Authenticated account owner |
| `/api/utils/pincode/{code}/` | Public |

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
- Current-user profile: `GET`, `PUT`, or `PATCH /api/profile/` (alias:
  `/api/auth/profile/`);
  password change: `POST /api/auth/change-password/`.
- Admin staff management: `/api/admin/staff/` and `/api/admin/staff/{id}/`.
  Deleting staff deactivates the account.
- Role CRUD: `/api/admin/roles/` and `/api/admin/roles/{id}/`.
  Set the `permissions` field to permission IDs to replace a role's grants, or
  use `POST /api/admin/roles/{id}/permissions/`. Seeded roles are system roles
  and cannot be deleted.
- User listing and role/status updates: `GET /api/admin/users/`,
  `PATCH /api/admin/users/{id}/role/`, and
  `PATCH /api/admin/users/{id}/status/`.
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
  to admin staff; filter by `user`, `model_name`, `created_from`, or
  `created_to`. Authentication and administrative changes are recorded with
  structured changes and without password values.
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

Appointment invoices are generated from server-calculated consultation, lab,
and medicine line items. Payment APIs record payment methods and lock paid
invoices; an external payment processor is not integrated.

The other Postman collection and environment assets are in `postman/`:
`MediCare_API.postman_collection.json` contains the complete documented API
surface and is the recommended collection for new testing;
`MediCare_Clinical.postman_collection.json`,
`MediCare_Member3.postman_collection.json`,
`MediCare_Receptionist_Local.postman_collection.json`, and
`MediCare_Local.postman_environment.json`. Import the environment and set it
active to use its `baseUrl`.

For staff authentication tests, register the staff account first, sign in as
an existing Admin using `/api/auth/login/admin/`, then list and approve the
pending registration. Admin accounts are provisioned separately and do not go
through staff approval. After approval, each staff member signs in through
their own role endpoint (for example, `/api/auth/login/pharmacist/`) and uses
the returned access token for that role's endpoints. Tokens identify the
individual account; staff should not share an Admin token. In the complete
Postman collection, successful login saves the active `accessToken` and also
retains role-specific token variables for later use.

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

Import `postman/MediCare_Receptionist_Local.postman_collection.json` and choose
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

- The receptionist dashboard includes daily billing summary metrics; invoice
  and payment records are available through the billing endpoints. Monthly
  revenue is also available from the admin dashboard using paid invoices.
- Appointment booking, cancellation/rescheduling, invoice and payment events,
  and completed lab reports create in-app notifications and send email using
  the configured Django backend. The example configuration writes messages to
  the console.
- Payment APIs record payments but do not integrate with an external payment
  processor.
- The prescriptions app provides external drug lookup and clinical
  prescription records linked to pharmacy dispensing records.
- Pincode lookup depends on the configured India Post API. A `503` indicates
  the provider request failed or returned an invalid response; it is not
  reported as a successful lookup.
- Production deployment, SMTP credentials, shared caching, and operational
  monitoring must be configured for the target environment.
