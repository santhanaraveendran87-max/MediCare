from accounts.models import AuditLog


def log_appointment_action(actor, action, appointment):
    AuditLog.objects.create(
        user=actor,
        action=action,
        model_name="Appointment",
        object_id=str(appointment.pk),
        description=(
            f"Appointment {appointment.pk}: {appointment.status} "
            f"for doctor {appointment.doctor_id} on {appointment.date}."
        ),
    )
