# MediCare
MediCare is a comprehensive backend system designed to streamline multi-department clinic operations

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

- The receptionist dashboard reports billing as unavailable with null totals
  because the `billing.Invoice` model and invoice/payment APIs have not been
  implemented.
- The notifications app does not yet provide a notification service.
- The Department model/relation is not present, so department-based doctor
  filtering is not available.
- Pincode lookup depends on the configured India Post API. A `503` indicates
  the provider request failed or returned an invalid response; it is not
  reported as a successful lookup.
