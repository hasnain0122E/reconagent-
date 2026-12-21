from datetime import date

import pytest

from app.domain.urgency import PaymentTerms, is_urgent

TODAY = date(2026, 12, 21)
INVOICED = date(2026, 12, 13)


@pytest.mark.parametrize(
    ("due", "urgent"),
    [(date(2026, 12, 24), True), (date(2026, 12, 25), False), (date(2026, 12, 1), True)],
)
def test_r31_due_within_3_days_or_overdue(due, urgent):
    assert is_urgent(INVOICED, due, PaymentTerms(), TODAY) is urgent


@pytest.mark.parametrize(("days", "urgent"), [(7, False), (8, True), (11, True), (12, False)])
def test_r31_discount_expiring_within_3_days(days, urgent):
    terms = PaymentTerms(30, early_discount_days=days)
    assert is_urgent(INVOICED, date(2027, 1, 30), terms, TODAY) is urgent


def test_r31_missing_due_date_uses_vendor_terms():
    assert is_urgent(INVOICED, None, PaymentTerms(10), TODAY)
    assert not is_urgent(INVOICED, None, PaymentTerms(30), TODAY)
    assert not is_urgent(None, None, PaymentTerms(10), TODAY)
