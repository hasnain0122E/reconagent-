import uuid
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.duplicates import check_duplicates, normalize_invoice_number
from app.schemas.matching import ExistingInvoice, ReasonCode
from tests.unit.builders import VENDOR, D

PAID = ExistingInvoice(
    id=uuid.UUID(int=50),
    vendor_id=VENDOR,
    invoice_number="INV42",
    invoice_date=date(2026, 12, 1),
    total=D("100.00"),
)


def _check(days=7, **changes):
    new = {"id": uuid.UUID(int=51), "invoice_number": "INV-0042", "invoice_date": date(2026, 12, 4)}
    return check_duplicates(PAID.model_copy(update=new | changes), [PAID], days)


def test_r12_t05_same_vendor_and_number_is_duplicate():
    result = _check(invoice_number="INV42", total=D("999"), invoice_date=date(2020, 1, 1))
    assert (result.reason, result.invoice_id) == (ReasonCode.DUPLICATE, PAID.id)


def test_r13_t06_same_number_after_normalising_is_near_duplicate():
    result = _check()
    assert (result.reason, result.invoice_id) == (ReasonCode.NEAR_DUPLICATE, PAID.id)


@pytest.mark.parametrize(("day", "reason"), [(8, ReasonCode.NEAR_DUPLICATE), (9, None)])
def test_r13_window_is_seven_days(day, reason):
    assert _check(invoice_date=date(2026, 12, day)).reason is reason


@pytest.mark.parametrize(
    "changes",
    [
        {"total": D("100.01")},
        {"invoice_number": "INV43"},
        {"invoice_number": None},
        {"invoice_date": None},
        {"vendor_id": uuid.UUID(int=2)},
        {"id": PAID.id, "invoice_number": "INV42"},  # an invoice is not its own duplicate
    ],
)
def test_r13_different_invoices_are_not_duplicates(changes):
    assert _check(**changes).reason is None


@pytest.mark.parametrize(
    ("number", "expected"),
    [("inv-0042", "INV42"), ("INV 42", "INV42"), ("0", "0"), ("A-100", "A100"), ("a–1", "A1")],
)
def test_r13_normalize(number, expected):
    assert normalize_invoice_number(number) == expected


@given(st.text(max_size=30))
def test_r13_normalize_is_idempotent(number):
    once = normalize_invoice_number(number)
    assert normalize_invoice_number(once) == once
