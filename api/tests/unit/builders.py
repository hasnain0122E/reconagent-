"""Small helpers that build valid test data; each test changes only what it is about."""

import uuid
from datetime import date
from decimal import Decimal

from app.schemas.invoice import InvoiceExtract, InvoiceLineExtract
from app.schemas.matching import GRNLineRecord, POLineRecord, PORecord
from app.schemas.settings import RuleSettings

D = Decimal
RULES = RuleSettings()
VENDOR = uuid.UUID(int=1)
CONFIDENT = dict.fromkeys(("vendor_name", "invoice_number", "invoice_date", "total", "lines"), 0.99)


def line(description="Office chair", qty="10", price="100.00", total=None) -> InvoiceLineExtract:
    line_total = D(total) if total is not None else D(qty) * D(price)
    return InvoiceLineExtract(
        description=description, qty=D(qty), unit_price=D(price), line_total=line_total
    )


def invoice(*lines: InvoiceLineExtract, **changes) -> InvoiceExtract:
    lines = lines or (line(),)
    subtotal = sum((item.line_total for item in lines), D(0))
    tax = changes.pop("tax", D(0))
    values = {
        "vendor_name": "Oakridge Furniture",
        "invoice_number": "INV-1",
        "invoice_date": date(2026, 12, 1),
        "due_date": date(2026, 12, 31),
        "po_number": "PO-1",
        "currency": "USD",
        "lines": list(lines),
        "subtotal": subtotal,
        "tax": tax,
        "total": subtotal + tax,
        "field_confidence": CONFIDENT,
    }
    return InvoiceExtract(**(values | changes))


def po_line(number=1, description="Office chair", qty="10", price="100.00", **changes):
    return POLineRecord(
        id=uuid.UUID(int=100 + number),
        line_no=number,
        description=description,
        qty_ordered=D(qty),
        unit_price=D(price),
        **changes,
    )


def po(*lines: POLineRecord, **changes) -> PORecord:
    return PORecord(po_number="PO-1", vendor_id=VENDOR, lines=lines or [po_line()], **changes)


def received(number=1, qty="10") -> GRNLineRecord:
    return GRNLineRecord(po_line_id=uuid.UUID(int=100 + number), qty_received=D(qty))
