from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.arithmetic import recompute, to_cents
from app.schemas.invoice import InvoiceExtract, InvoiceLineExtract
from tests.unit.builders import D, invoice, line


def _fields(extract):
    return [mismatch.field for mismatch in recompute(extract).mismatches]


def test_r08_correct_invoice_has_no_mismatch():
    assert recompute(invoice(line(), line("Desk", "2", "300.00"), tax=D("80.00"))).ok


def test_r08_t08_lines_do_not_add_up_to_total():
    assert _fields(invoice(subtotal=D("900"), total=D("900"))) == ["subtotal"]
    assert _fields(invoice(total=D("1100"))) == ["total"]


def test_r08_wrong_line_total():
    assert "lines[1].line_total" in _fields(invoice(line(total="999.00")))


@pytest.mark.parametrize(("total", "ok"), [("1000.01", True), ("999.99", True), ("1000.02", False)])
def test_r08_one_cent_is_allowed_two_are_not(total, ok):
    assert recompute(invoice(total=D(total))).ok is ok


def test_r08_rounds_half_up():
    assert to_cents(D("0.125")) == D("0.13")  # banker's rounding would give 0.12
    assert recompute(invoice(line(qty="3", price="0.335", total="1.01"))).ok


def test_r08_discount_and_shipping_lines_count():
    extract = invoice(line(), line("Discount", "1", "-50.00"), line("Shipping", "1", "20.00"))
    assert extract.total == D("970.00")
    assert recompute(extract).ok


def test_r08_credit_note_and_zero_amount():
    assert recompute(invoice(line(qty="-1"))).total == D("-100.00")
    assert recompute(invoice(line(price="0"))).ok


def test_r07_missing_values_are_not_mismatches():
    bare = InvoiceExtract(lines=[InvoiceLineExtract(line_total=D("5"))])
    result = recompute(bare)
    assert result.ok
    assert result.total == D("5.00")


amounts = st.decimals(min_value=0, max_value=10_000, places=2)


@given(
    lines=st.lists(st.tuples(st.integers(1, 500), amounts), min_size=1, max_size=8),
    tax=amounts,
)
def test_r08_recomputed_totals_always_pass(lines, tax):
    extract = InvoiceExtract(
        lines=[InvoiceLineExtract(qty=Decimal(q), unit_price=p) for q, p in lines], tax=tax
    )
    first = recompute(extract)
    stated = extract.model_copy(update={"subtotal": first.subtotal, "total": first.total})
    assert recompute(stated).ok


def test_r07_model_is_asked_for_every_field_but_may_answer_null():
    """An optional field is silently left out, and R-08 then has no line total to check."""
    schema = InvoiceExtract.model_json_schema()
    line = schema["$defs"]["InvoiceLineExtract"]
    assert set(schema["required"]) == set(InvoiceExtract.model_fields)
    assert "line_total" in line["required"]
    assert InvoiceExtract(lines=[{}]).lines[0].line_total is None
