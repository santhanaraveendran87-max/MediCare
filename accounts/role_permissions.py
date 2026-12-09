"""Default least-privilege permissions for built-in staff roles."""


RECEPTIONIST_PERMISSIONS = (
    ("patients", "create"),
    ("patients", "view"),
    ("patients", "update"),
    ("doctors", "view"),
    ("doctors", "view_all"),
    ("doctors", "view_schedules"),
    ("doctors", "view_all_schedules"),
    ("doctors", "view_leaves"),
    ("doctors", "view_all_leaves"),
    ("appointments", "book_for_patient"),
    ("appointments", "view"),
    ("appointments", "reschedule"),
    ("appointments", "cancel"),
    ("appointments", "check_in"),
    ("appointments", "mark_no_show"),
    ("appointments", "view_queue"),
    ("appointments", "view_receptionist_dashboard"),
    ("billing", "create"),
    ("billing", "view"),
    ("billing", "update"),
    ("billing", "record_payment"),
)


DOCTOR_PERMISSIONS = (
    ("doctors", "view"),
    ("doctors", "update"),
    ("doctors", "view_schedules"),
    ("doctors", "manage_schedules"),
    ("doctors", "view_leaves"),
    ("doctors", "manage_leaves"),
    ("doctors", "view_dashboard"),
    ("doctors", "manage_appointments"),
    ("doctors", "mark_no_show"),
    ("appointments", "view_own"),
    ("appointments", "view_own_queue"),
    ("consultations", "create"),
    ("consultations", "view"),
    ("consultations", "update"),
    ("consultations", "complete"),
    ("consultations", "history_view"),
    ("laboratory", "order_create"),
    ("laboratory", "order_view"),
    ("laboratory", "view"),
    ("laboratory", "report_download"),
    ("prescriptions", "create"),
    ("prescriptions", "view"),
    ("prescriptions", "medicine_view"),
)


LAB_TECHNICIAN_PERMISSIONS = (
    ("laboratory", "view"),
    ("laboratory", "order_view"),
    ("laboratory", "order_view_all"),
    ("laboratory", "order_update_status"),
    ("laboratory", "report_upload"),
    ("laboratory", "report_download"),
)


PATIENT_PERMISSIONS = (
    ("laboratory", "order_view"),
    ("laboratory", "report_download"),
    ("prescriptions", "view"),
    ("consultations", "view"),
    ("consultations", "history_view"),
)


DEFAULT_ROLE_PERMISSIONS = {
    "Doctor": DOCTOR_PERMISSIONS,
    "Receptionist": RECEPTIONIST_PERMISSIONS,
    "Lab Technician": LAB_TECHNICIAN_PERMISSIONS,
    "Patient": PATIENT_PERMISSIONS,
}
