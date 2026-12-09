from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from accounts.services.audit import log_audit_event
from appointments.models import Appointment
from laboratory.models import LabTest
from notifications.models import Notification
from notifications.services import create_notification, notify_receptionists
from patients.models import PatientProfile
from pharmacy.models import Prescription

from .models import Invoice, InvoiceItem, Payment


def _resolve_patient_fields(prescription):
    patient_user = prescription.patient
    patient_profile = getattr(patient_user, "patient_profile", None) if patient_user else None
    patient_name = (prescription.patient_name or "").strip()
    if not patient_name and patient_user is not None:
        patient_name = (
            f"{patient_user.first_name} {patient_user.last_name}".strip()
            or patient_user.email
        )
    return patient_profile, patient_user, patient_name


def generate_pharmacy_invoice(
    *,
    prescription_id,
    pharmacist,
    tax_amount=Decimal("0.00"),
    discount_amount=Decimal("0.00"),
    notes="",
):
    """Atomically generate an itemized medicine invoice for a dispensed prescription."""
    tax_amount = Decimal(tax_amount).quantize(Decimal("0.01"))
    discount_amount = Decimal(discount_amount).quantize(Decimal("0.01"))

    if tax_amount < 0:
        raise ValidationError({"tax_amount": "Tax amount cannot be negative."})
    if discount_amount < 0:
        raise ValidationError({"discount_amount": "Discount amount cannot be negative."})

    with transaction.atomic():
        prescription = Prescription.objects.select_for_update().get(pk=prescription_id)

        if prescription.status != Prescription.Status.DISPENSED:
            raise ValidationError(
                {
                    "prescription": (
                        f"Prescription #{prescription.pk} must be dispensed before "
                        f"generating an invoice (current status: '{prescription.status}')."
                    )
                }
            )

        existing = (
            Invoice.objects.select_for_update()
            .filter(prescription=prescription)
            .exclude(status=Invoice.Status.VOID)
            .first()
        )
        if existing is not None:
            raise ValidationError(
                {
                    "prescription": (
                        f"Invoice {existing.invoice_number} has already been generated "
                        f"for Prescription #{prescription.pk}."
                    )
                }
            )

        items = list(prescription.items.select_related("medicine").order_by("id"))
        if not items:
            raise ValidationError(
                {"prescription": "Cannot generate an invoice for a prescription with no items."}
            )

        subtotal = Decimal("0.00")
        prepared_items = []
        for item in items:
            unit_price = (
                item.unit_price if item.unit_price is not None else item.medicine.price
            ).quantize(Decimal("0.01"))
            line_total = (unit_price * item.quantity).quantize(Decimal("0.01"))
            subtotal += line_total
            prepared_items.append((item, unit_price, line_total))

        if discount_amount > subtotal + tax_amount:
            raise ValidationError(
                {"discount_amount": "Discount cannot exceed subtotal plus tax."}
            )

        grand_total = (subtotal + tax_amount - discount_amount).quantize(Decimal("0.01"))
        patient_profile, patient_user, patient_name = _resolve_patient_fields(prescription)
        try:
            appointment = prescription.clinical_record.consultation.appointment
        except ObjectDoesNotExist:
            appointment = None

        invoice = Invoice.objects.create(
            patient=patient_profile,
            patient_user=patient_user,
            patient_name=patient_name,
            appointment=appointment,
            prescription=prescription,
            created_by=pharmacist,
            subtotal=subtotal,
            tax_amount=tax_amount,
            discount_amount=discount_amount,
            amount=grand_total,
            status=Invoice.Status.ISSUED,
            payment_status=Invoice.PaymentStatus.PENDING,
            notes=(notes or "").strip(),
        )

        InvoiceItem.objects.bulk_create(
            [
                InvoiceItem(
                    invoice=invoice,
                    item_type=InvoiceItem.ItemType.MEDICINE,
                    medicine=item.medicine,
                    prescription_item=item,
                    description=item.medicine.name,
                    manufacturer=item.medicine.manufacturer,
                    quantity=item.quantity,
                    unit_price=unit_price,
                    total_price=line_total,
                )
                for item, unit_price, line_total in prepared_items
            ]
        )

    return invoice


def recalculate_invoice_totals(invoice, *, tax_amount=None, discount_amount=None):
    """Recalculate invoice subtotal and grand total after unpaid edits."""
    if invoice.is_paid:
        raise ValidationError({"detail": "Paid invoices cannot be modified."})

    subtotal = sum(
        (item.total_price for item in invoice.items.all()),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))
    new_tax = Decimal(invoice.tax_amount if tax_amount is None else tax_amount).quantize(
        Decimal("0.01")
    )
    new_discount = Decimal(
        invoice.discount_amount if discount_amount is None else discount_amount
    ).quantize(Decimal("0.01"))

    if new_tax < 0:
        raise ValidationError({"tax_amount": "Tax amount cannot be negative."})
    if new_discount < 0:
        raise ValidationError({"discount_amount": "Discount amount cannot be negative."})
    if new_discount > subtotal + new_tax:
        raise ValidationError({"discount_amount": "Discount cannot exceed subtotal plus tax."})

    invoice.subtotal = subtotal
    invoice.tax_amount = new_tax
    invoice.discount_amount = new_discount
    invoice.amount = (subtotal + new_tax - new_discount).quantize(Decimal("0.01"))
    invoice.save(update_fields=["subtotal", "tax_amount", "discount_amount", "amount"])
    return invoice


def record_invoice_payment(
    *,
    invoice_id,
    recorded_by,
    payment_method,
    amount=None,
    transaction_reference="",
    notes="",
):
    """Atomically record a full payment against an unpaid invoice."""
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        if invoice.status == Invoice.Status.VOID:
            raise ValidationError({"status": "Cannot record payment for a void invoice."})
        if invoice.is_paid:
            raise ValidationError(
                {"status": f"Invoice {invoice.invoice_number} is already paid."}
            )

        paid_amount = (
            invoice.amount if amount is None else Decimal(amount).quantize(Decimal("0.01"))
        )
        if paid_amount <= 0:
            raise ValidationError({"amount": "Payment amount must be greater than zero."})
        if paid_amount != invoice.amount:
            raise ValidationError(
                {
                    "amount": (
                        f"Payment amount ({paid_amount}) must match invoice grand total "
                        f"({invoice.amount})."
                    )
                }
            )

        payment = Payment.objects.create(
            invoice=invoice,
            amount=paid_amount,
            payment_method=payment_method,
            transaction_reference=(transaction_reference or "").strip(),
            recorded_by=recorded_by,
            notes=(notes or "").strip(),
        )
        invoice.status = Invoice.Status.PAID
        invoice.payment_status = Invoice.PaymentStatus.PAID
        invoice.paid_at = timezone.now()
        invoice.save(update_fields=["status", "payment_status", "paid_at"])

    return invoice, payment


class DuplicatePaymentError(APIException):
    status_code = 409
    default_detail = "This invoice has already been paid."
    default_code = "duplicate_payment"


class InvoiceStateError(APIException):
    status_code = 409
    default_detail = "The invoice cannot transition in its current state."
    default_code = "invalid_invoice_state"


def _build_line_items(
    *,
    appointment_obj,
    consultation_fee,
    laboratory_charges,
    medicine_charges,
    lab_test_ids,
    prescription_id,
    items,
):
    line_items = []

    for item in items:
        quantity = item["quantity"]
        unit_price = Decimal(item["unit_price"])
        line_items.append({
            "category": item["category"],
            "description": item["description"],
            "quantity": quantity,
            "unit_price": unit_price,
            "total_price": (unit_price * quantity).quantize(Decimal("0.01")),
        })

    if lab_test_ids:
        unique_ids = list(dict.fromkeys(lab_test_ids))
        tests_by_id = {
            test.pk: test
            for test in LabTest.objects.filter(pk__in=unique_ids)
        }
        missing = [test_id for test_id in unique_ids if test_id not in tests_by_id]
        if missing:
            raise ValidationError({
                "lab_test_ids": f"Unknown lab test ID(s): {missing}."
            })
        for test_id in lab_test_ids:
            test = tests_by_id[test_id]
            line_items.append({
                "category": InvoiceItem.Category.LABORATORY,
                "description": f"Lab Test: {test.name}",
                "quantity": 1,
                "unit_price": test.price,
                "total_price": test.price,
            })

    if prescription_id is not None:
        try:
            prescription = Prescription.objects.prefetch_related(
                "items__medicine"
            ).get(pk=prescription_id)
        except Prescription.DoesNotExist as exc:
            raise ValidationError({
                "prescription_id": "Prescription not found."
            }) from exc
        for rx_item in prescription.items.all():
            unit_price = (
                rx_item.unit_price
                if rx_item.unit_price is not None
                else rx_item.medicine.price
            )
            total_price = (unit_price * rx_item.quantity).quantize(Decimal("0.01"))
            line_items.append({
                "category": InvoiceItem.Category.MEDICINE,
                "description": f"Medicine: {rx_item.medicine.name}",
                "quantity": rx_item.quantity,
                "unit_price": unit_price,
                "total_price": total_price,
            })

    if consultation_fee is not None:
        if consultation_fee > 0:
            line_items.append({
                "category": InvoiceItem.Category.CONSULTATION,
                "description": "Consultation fee",
                "quantity": 1,
                "unit_price": consultation_fee,
                "total_price": consultation_fee,
            })
    elif (
        appointment_obj is not None
        and not any(
            item["category"] == InvoiceItem.Category.CONSULTATION
            for item in line_items
        )
    ):
        doctor_fee = appointment_obj.doctor.consultation_fee
        line_items.append({
            "category": InvoiceItem.Category.CONSULTATION,
            "description": (
                f"Consultation: Dr. {appointment_obj.doctor.user.first_name} "
                f"{appointment_obj.doctor.user.last_name}"
            ).strip(),
            "quantity": 1,
            "unit_price": doctor_fee,
            "total_price": doctor_fee,
        })

    if laboratory_charges is not None and laboratory_charges > 0:
        line_items.append({
            "category": InvoiceItem.Category.LABORATORY,
            "description": "Laboratory charges",
            "quantity": 1,
            "unit_price": laboratory_charges,
            "total_price": laboratory_charges,
        })

    if medicine_charges is not None and medicine_charges > 0:
        line_items.append({
            "category": InvoiceItem.Category.MEDICINE,
            "description": "Medicine charges",
            "quantity": 1,
            "unit_price": medicine_charges,
            "total_price": medicine_charges,
        })

    return line_items


def create_invoice(
    *,
    actor,
    patient=None,
    appointment=None,
    consultation_fee=None,
    laboratory_charges=None,
    medicine_charges=None,
    lab_test_ids=None,
    prescription_id=None,
    items=None,
    notes="",
):
    lab_test_ids = lab_test_ids or []
    items = items or []

    appointment_obj = None
    if appointment is not None:
        try:
            appointment_obj = Appointment.objects.select_related(
                "patient__user",
                "doctor__user",
            ).get(pk=appointment)
        except Appointment.DoesNotExist as exc:
            raise ValidationError({
                "appointment": "Appointment not found."
            }) from exc

    if patient is None:
        patient_obj = appointment_obj.patient
    else:
        try:
            patient_obj = PatientProfile.objects.select_related("user").get(
                pk=patient
            )
        except PatientProfile.DoesNotExist as exc:
            raise ValidationError({
                "patient": "Patient not found."
            }) from exc

    if (
        appointment_obj is not None
        and appointment_obj.patient_id != patient_obj.pk
    ):
        raise ValidationError({
            "patient": "Invoice patient must match the appointment patient."
        })

    line_items = _build_line_items(
        appointment_obj=appointment_obj,
        consultation_fee=consultation_fee,
        laboratory_charges=laboratory_charges,
        medicine_charges=medicine_charges,
        lab_test_ids=lab_test_ids,
        prescription_id=prescription_id,
        items=items,
    )

    calc_consultation = sum(
        (
            item["total_price"]
            for item in line_items
            if item["category"] == InvoiceItem.Category.CONSULTATION
        ),
        Decimal("0.00"),
    )
    calc_laboratory = sum(
        (
            item["total_price"]
            for item in line_items
            if item["category"] == InvoiceItem.Category.LABORATORY
        ),
        Decimal("0.00"),
    )
    calc_medicine = sum(
        (
            item["total_price"]
            for item in line_items
            if item["category"] == InvoiceItem.Category.MEDICINE
        ),
        Decimal("0.00"),
    )
    calc_other = sum(
        (
            item["total_price"]
            for item in line_items
            if item["category"] == InvoiceItem.Category.OTHER
        ),
        Decimal("0.00"),
    )
    total_amount = (
        calc_consultation + calc_laboratory + calc_medicine + calc_other
    ).quantize(Decimal("0.01"))
    patient_name = (
        f"{patient_obj.user.first_name} {patient_obj.user.last_name}".strip()
    )
    prescription = None
    if prescription_id is not None:
        prescription = Prescription.objects.get(pk=prescription_id)

    with transaction.atomic():
        invoice = Invoice.objects.create(
            patient=patient_obj,
            patient_user=patient_obj.user,
            patient_name=patient_name,
            appointment=appointment_obj,
            prescription=prescription,
            consultation_fee=calc_consultation.quantize(Decimal("0.01")),
            laboratory_charges=calc_laboratory.quantize(Decimal("0.01")),
            medicine_charges=calc_medicine.quantize(Decimal("0.01")),
            subtotal=total_amount,
            amount=total_amount,
            status=Invoice.Status.ISSUED,
            payment_status=Invoice.PaymentStatus.PENDING,
            notes=notes,
            created_by=actor if actor and actor.is_authenticated else None,
        )
        if line_items:
            InvoiceItem.objects.bulk_create([
                InvoiceItem(
                    invoice=invoice,
                    item_type=item["category"],
                    description=item["description"],
                    quantity=item["quantity"],
                    unit_price=item["unit_price"],
                    total_price=item["total_price"],
                )
                for item in line_items
            ])

        log_audit_event(
            actor=actor,
            action="invoice_created",
            instance=invoice,
            description=(
                f"Invoice {invoice.invoice_number} generated for patient "
                f"{patient_obj.pk} (total={invoice.amount})."
            ),
        )
        notify_receptionists(
            title=f"Invoice {invoice.invoice_number} issued",
            message=(
                f"Invoice {invoice.invoice_number} for {patient_name} "
                f"(amount {invoice.amount}) is awaiting payment."
            ),
            notification_type=Notification.Type.INVOICE_CREATED,
            related_appointment=appointment_obj,
            related_invoice=invoice,
        )
        create_notification(
            recipient=patient_obj.user,
            title="Invoice issued",
            message=(
                f"Invoice {invoice.invoice_number} is available in your "
                "MediCare account."
            ),
            notification_type=Notification.Type.INVOICE_CREATED,
            related_appointment=appointment_obj,
            related_invoice=invoice,
        )

    return (
        Invoice.objects.select_related("patient__user", "appointment")
        .prefetch_related("items", "payments__recorded_by")
        .get(pk=invoice.pk)
    )


def record_payment(
    *,
    invoice_id,
    actor,
    payment_method,
    amount=None,
    transaction_reference="",
    notes="",
):
    try:
        with transaction.atomic():
            invoice = (
                Invoice.objects.select_for_update(of=("self",))
                .select_related("patient__user", "appointment")
                .get(pk=invoice_id)
            )
            if (
                invoice.status == Invoice.Status.PAID
                or Payment.objects.filter(invoice=invoice).exists()
            ):
                raise DuplicatePaymentError()
            if invoice.status == Invoice.Status.VOID:
                raise ValidationError({
                    "invoice": "Void invoices cannot be paid."
                })

            resolved_amount = (
                Decimal(amount).quantize(Decimal("0.01"))
                if amount is not None
                else invoice.amount
            )
            if resolved_amount != invoice.amount:
                raise ValidationError({
                    "amount": (
                        f"Payment amount must equal the invoice total "
                        f"({invoice.amount})."
                    )
                })

            now = timezone.now()
            payment = Payment.objects.create(
                invoice=invoice,
                amount=resolved_amount,
                payment_method=payment_method,
                transaction_reference=transaction_reference,
                notes=notes,
                recorded_by=actor,
            )
            invoice.status = Invoice.Status.PAID
            invoice.payment_status = Invoice.PaymentStatus.PAID
            invoice.paid_at = now
            invoice.save(update_fields=["status", "payment_status", "paid_at"])

            log_audit_event(
                actor=actor,
                action="payment_recorded",
                instance=payment,
                description=(
                    f"Payment recorded for {invoice.invoice_number} "
                    f"via {payment_method} ({resolved_amount})."
                ),
            )
            patient_name = invoice.patient_name
            notify_receptionists(
                title=f"Payment received for {invoice.invoice_number}",
                message=(
                    f"Payment of {resolved_amount} ({payment_method}) "
                    f"received from {patient_name}."
                ),
                notification_type=Notification.Type.PAYMENT_RECEIVED,
                related_appointment=invoice.appointment,
                related_invoice=invoice,
            )
            if invoice.patient_user_id:
                create_notification(
                    recipient=invoice.patient_user,
                    title="Payment received",
                    message=(
                        f"Payment for invoice {invoice.invoice_number} was "
                        "recorded."
                    ),
                    notification_type=Notification.Type.PAYMENT_RECEIVED,
                    related_appointment=invoice.appointment,
                    related_invoice=invoice,
                )
            return payment
    except Invoice.DoesNotExist as exc:
        raise NotFound("Invoice not found.") from exc
    except IntegrityError as exc:
        raise DuplicatePaymentError() from exc


def void_invoice(*, invoice_id, actor):
    try:
        with transaction.atomic():
            invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
            if invoice.status == Invoice.Status.PAID:
                raise InvoiceStateError("Paid invoices cannot be voided.")
            if invoice.status == Invoice.Status.VOID:
                raise InvoiceStateError("This invoice is already void.")
            invoice.status = Invoice.Status.VOID
            invoice.save(update_fields=["status"])
            log_audit_event(
                actor=actor,
                action="invoice_voided",
                instance=invoice,
                description=f"Invoice {invoice.invoice_number} voided.",
            )
            return (
                Invoice.objects.select_related("patient__user", "appointment")
                .prefetch_related("items", "payments__recorded_by")
                .get(pk=invoice.pk)
            )
    except Invoice.DoesNotExist as exc:
        raise NotFound("Invoice not found.") from exc
