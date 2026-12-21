import time
import uuid
from datetime import date

import pytest

from app.domain.reconciliation import (
    MAX_COMBINATIONS,
    BankLine,
    MatchKind,
    PayableInvoice,
    match_bank_line,
    subset_sum_match,
)
from tests.unit.builders import RULES, VENDOR, D

PAID_ON = date(2026, 12, 10)


def payable(number, total, vendor=VENDOR, name="Oakridge Furniture", due=PAID_ON):
    return PayableInvoice(uuid.UUID(int=number), vendor, name, f"INV-{number}", D(total), due)


def debit(amount, reference="", on=PAID_ON):
    return BankLine(on, D(amount), reference)


def kinds(line, *invoices):
    return [(c.invoice_ids[0].int, c.kind) for c in match_bank_line(line, invoices, RULES)]


@pytest.mark.parametrize(
    "reference",
    ["INV-42", "payment inv 0042 thanks", "INV42/DEC", "OAKRIDGE FURNITURE dec"],
)
def test_r32_exact_amount_and_reference(reference):
    line = debit("-100.00", reference, on=date(2020, 1, 1))
    assert kinds(line, payable(42, "100.00")) == [(42, MatchKind.REFERENCE)]


def test_r32_reference_needs_the_exact_amount():
    assert kinds(debit("-97.00", "INV-42"), payable(42, "100.00")) == []


def test_r32_number_inside_another_number_is_not_a_reference():
    line = debit("-100.00", "INV-1420", on=date(2020, 1, 1))
    assert kinds(line, payable(42, "100.00")) == []


@pytest.mark.parametrize(("day", "found"), [(15, True), (16, False), (5, True), (4, False)])
def test_r32_date_window_is_5_days(day, found):
    result = kinds(debit("-100.00", on=date(2026, 12, day)), payable(42, "100.00"))
    assert result == ([(42, MatchKind.DATE_WINDOW)] if found else [])


def test_r32_ambiguous_amount_returns_every_candidate():
    assert len(kinds(debit("-100.00"), payable(1, "100.00"), payable(2, "100.00"))) == 2


def test_r32_money_coming_in_is_ignored():
    assert kinds(debit("100.00", "INV-42"), payable(42, "100.00")) == []


def combos(amount, *invoices, **options):
    found = subset_sum_match(D(amount), invoices, **options)
    return [sorted(i.int for i in candidate.invoice_ids) for candidate in found]


def test_r33_t14_one_payment_for_three_invoices():
    invoices = [payable(1, "100.10"), payable(2, "250.20"), payable(3, "75.05"), payable(4, "9")]
    assert combos("425.35", *invoices) == [[1, 2, 3]]


def test_r33_must_add_up_exactly():
    assert combos("425.34", payable(1, "100.10"), payable(2, "250.20"), payable(3, "75.05")) == []


def test_r33_a_single_invoice_is_not_a_combination():
    assert combos("100", payable(1, "100")) == []


def test_r33_at_most_six_invoices():
    seven = [payable(n, "10") for n in range(1, 8)]
    assert combos("70", *seven) == []
    assert len(combos("60", *seven)[0]) == 6
    assert combos("30", *seven[:3], max_n=2) == []


def test_r33_only_one_vendor_per_payment():
    assert combos("30", payable(1, "10"), payable(2, "20", vendor=uuid.UUID(int=8))) == []


def test_r33_large_vendor_stays_fast():
    many = [payable(n, f"{100 + n}.37") for n in range(1, 301)]
    start = time.perf_counter()
    assert len(combos("1000.01", *many)) <= MAX_COMBINATIONS
    assert time.perf_counter() - start < 5
