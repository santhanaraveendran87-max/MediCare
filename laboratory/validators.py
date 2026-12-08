from django.db import models
from rest_framework import serializers


MAX_LAB_REPORT_SIZE = 5 * 1024 * 1024


class LabOrderStatus(models.TextChoices):
    PENDING = "Pending", "Pending"
    IN_PROGRESS = "In Progress", "In Progress"
    COMPLETED = "Completed", "Completed"


LAB_ORDER_STATUS_TRANSITIONS = {
    LabOrderStatus.PENDING: {LabOrderStatus.IN_PROGRESS},
    LabOrderStatus.IN_PROGRESS: {LabOrderStatus.COMPLETED},
    LabOrderStatus.COMPLETED: set(),
}


def validate_lab_order_status_transition(current_status, new_status):
    try:
        current = LabOrderStatus(current_status)
        new = LabOrderStatus(new_status)
    except (TypeError, ValueError):
        raise serializers.ValidationError("Invalid laboratory order status.")

    if new not in LAB_ORDER_STATUS_TRANSITIONS[current]:
        raise serializers.ValidationError(
            f"Invalid status transition: {current.label} -> {new.label}."
        )
    return new


def validate_lab_report_pdf(upload):
    if upload is None:
        raise serializers.ValidationError("A PDF report is required.")

    name = getattr(upload, "name", "")
    if not name or not str(name).lower().endswith(".pdf"):
        raise serializers.ValidationError("Laboratory report must use the .pdf extension.")

    original_position = upload.tell() if hasattr(upload, "tell") else 0
    try:
        upload.seek(0, 2)
        size = upload.tell()
        upload.seek(0)

        if size == 0:
            raise serializers.ValidationError("Laboratory report cannot be empty.")
        if size > MAX_LAB_REPORT_SIZE:
            raise serializers.ValidationError("Laboratory report cannot exceed 5 MB.")

        header = upload.read(5)
        if header != b"%PDF-":
            raise serializers.ValidationError("The uploaded file is not a valid PDF.")

        upload.seek(0)
        tail = upload.read()
        if b"%%EOF" not in tail[-1024:]:
            raise serializers.ValidationError("The uploaded PDF is structurally incomplete.")
    finally:
        if hasattr(upload, "seek"):
            upload.seek(original_position)

    return upload
