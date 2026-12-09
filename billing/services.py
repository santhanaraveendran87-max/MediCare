from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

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
    """Atomically record a payment against an unpaid invoice and mark it Paid."""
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
