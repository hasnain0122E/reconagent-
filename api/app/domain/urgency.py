"""R-31: invoices that need attention now."""

from dataclasses import dataclass
from datetime import date, timedelta

URGENT_DAYS = 3


@dataclass(frozen=True)
class PaymentTerms:
    payment_terms_days: int = 30
    early_discount_days: int | None = None


def due_date_for(
    invoice_date: date | None, due_date: date | None, terms: PaymentTerms
) -> date | None:
    """The printed due date, or invoice date plus the vendor's payment terms."""
    if due_date is not None or invoice_date is None:
        return due_date
    return invoice_date + timedelta(days=terms.payment_terms_days)


def is_urgent(
    invoice_date: date | None, due_date: date | None, terms: PaymentTerms, today: date
) -> bool:
    """Due within 3 days or overdue, or an early-payment discount about to expire."""
    due = due_date_for(invoice_date, due_date, terms)
    if due is not None and (due - today).days <= URGENT_DAYS:
        return True
    if invoice_date is None or not terms.early_discount_days:
        return False
    days_left = (invoice_date + timedelta(days=terms.early_discount_days) - today).days
    return 0 <= days_left <= URGENT_DAYS
