from datetime import date

import pytest

from app.domain.confidence import implausible_dates, incomplete_lines, low_confidence_fields
from tests.unit.builders import CONFIDENT, invoice, line

TODAY = date(2026, 12, 21)


@pytest.mark.parametrize(("score", "flagged"), [(0.79, True), (0.80, False), (1.0, False)])
def test_r06_threshold_is_080(score, flagged):
    extract = invoice(field_confidence=CONFIDENT | {"total": score})
    assert (low_confidence_fields(extract) == ["total"]) is flagged


def test_r06_missing_value_or_missing_score_is_flagged():
    assert low_confidence_fields(invoice(invoice_number=None)) == ["invoice_number"]
    assert low_confidence_fields(invoice(lines=[])) == ["lines"]
    assert len(low_confidence_fields(invoice(field_confidence={}))) == 5


def test_r06_optional_fields_are_not_flagged():
    assert low_confidence_fields(invoice(due_date=None, vendor_tax_id=None)) == []


def test_r06_lines_without_quantity_or_price_need_confirmation():
    broken = line().model_copy(update={"qty": None})
    assert incomplete_lines(invoice(line(), broken)) == ["lines[2].qty"]


def test_future_dated_invoice_needs_confirmation():
    assert implausible_dates(invoice(invoice_date=date(2026, 12, 22)), TODAY) == ["invoice_date"]
    assert implausible_dates(invoice(invoice_date=TODAY), TODAY) == []


def test_due_date_before_invoice_date_needs_confirmation():
    assert implausible_dates(invoice(due_date=date(2026, 11, 30)), TODAY) == ["due_date"]
