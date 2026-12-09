from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Medicine, Prescription, StockTransaction


def adjust_medicine_stock(*, medicine_id, pharmacist, action, quantity, notes=""):
    """Atomically adjust a medicine's stock quantity and record a StockTransaction."""
    if quantity is None or quantity <= 0:
        raise ValidationError({"quantity": "Quantity must be greater than zero."})

    with transaction.atomic():
        medicine = Medicine.objects.select_for_update().get(pk=medicine_id)
        previous_stock = medicine.stock_quantity

        if action == "restock":
            new_stock = previous_stock + quantity
            tx_type = StockTransaction.TransactionType.RESTOCK
        elif action == "deduct":
            if quantity > previous_stock:
                raise ValidationError(
                    {
                        "quantity": (
                            f"Cannot deduct {quantity} units of {medicine.name}; "
                            f"only {previous_stock} in stock."
                        )
                    }
                )
            new_stock = previous_stock - quantity
            tx_type = StockTransaction.TransactionType.DEDUCT
        elif action == "expired_removal":
            if quantity > previous_stock:
                raise ValidationError(
                    {
                        "quantity": (
                            f"Cannot remove {quantity} expired units of {medicine.name}; "
                            f"only {previous_stock} in stock."
                        )
                    }
                )
            new_stock = previous_stock - quantity
            tx_type = StockTransaction.TransactionType.EXPIRED_REMOVAL
        elif action == "set":
            new_stock = quantity
            tx_type = StockTransaction.TransactionType.ADJUSTMENT
        else:
            raise ValidationError({"action": "Invalid stock action."})

        medicine.stock_quantity = new_stock
        medicine.save(update_fields=["stock_quantity", "updated_at"])

        stock_tx = StockTransaction.objects.create(
            medicine=medicine,
            pharmacist=pharmacist,
            transaction_type=tx_type,
            quantity_changed=new_stock - previous_stock,
            previous_stock=previous_stock,
            new_stock=new_stock,
            notes=notes,
        )

    return medicine, stock_tx


def dispense_prescription(*, prescription_id, pharmacist, notes=""):
    """Atomically validate stock/expiry and dispense all items of a pending prescription."""
    today = timezone.localdate()

    with transaction.atomic():
        prescription = Prescription.objects.select_for_update().get(pk=prescription_id)

        if prescription.status != Prescription.Status.PENDING:
            raise ValidationError(
                {"status": f"Prescription #{prescription.pk} is already {prescription.status}."}
            )

        items = list(prescription.items.select_related("medicine").order_by("medicine_id"))
        if not items:
            raise ValidationError({"items": "Cannot dispense a prescription with no items."})

        medicine_ids = [item.medicine_id for item in items]
        locked_medicines = {
            med.id: med
            for med in Medicine.objects.select_for_update()
            .filter(id__in=medicine_ids)
            .order_by("id")
        }

        errors = []
        for item in items:
            medicine = locked_medicines[item.medicine_id]
            if medicine.expiry_date < today:
                errors.append(
                    f"{medicine.name} expired on {medicine.expiry_date} and cannot be dispensed."
                )
            elif medicine.stock_quantity < item.quantity:
                errors.append(
                    f"Insufficient stock for {medicine.name}: "
                    f"requested {item.quantity}, available {medicine.stock_quantity}."
                )

        if errors:
            raise ValidationError({"detail": errors})

        low_stock_warnings = []
        for item in items:
            medicine = locked_medicines[item.medicine_id]
            previous_stock = medicine.stock_quantity
            new_stock = previous_stock - item.quantity

            medicine.stock_quantity = new_stock
            medicine.save(update_fields=["stock_quantity", "updated_at"])

            if item.unit_price is None:
                item.unit_price = medicine.price
                item.save(update_fields=["unit_price"])

            StockTransaction.objects.create(
                medicine=medicine,
                pharmacist=pharmacist,
                transaction_type=StockTransaction.TransactionType.DISPENSE,
                quantity_changed=-item.quantity,
                previous_stock=previous_stock,
                new_stock=new_stock,
                notes=notes or f"Dispensed for Prescription #{prescription.pk}",
            )

            if new_stock <= medicine.low_stock_threshold:
                low_stock_warnings.append(
                    {
                        "medicine_id": medicine.id,
                        "medicine_name": medicine.name,
                        "remaining_stock": new_stock,
                        "low_stock_threshold": medicine.low_stock_threshold,
                    }
                )

        prescription.status = Prescription.Status.DISPENSED
        prescription.dispensed_by = pharmacist
        prescription.dispensed_at = timezone.now()
        if notes:
            prescription.notes = (
                f"{prescription.notes}\n{notes}".strip() if prescription.notes else notes
            )
        prescription.save(update_fields=["status", "dispensed_by", "dispensed_at", "notes", "updated_at"])

    return prescription, low_stock_warnings
