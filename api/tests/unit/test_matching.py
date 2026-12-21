import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.matching import price_within_tolerance, three_way_match, total_within_tolerance
from app.schemas.matching import ReasonCode as Code
from tests.unit.builders import RULES, VENDOR, D, invoice, line, po, po_line, received


def match(extract, order=None, grns=None, vendor_id=VENDOR):
    grns = [received()] if grns is None else grns
    return three_way_match(extract, order or po(), grns, RULES, vendor_id)


def test_r20_t01_clean_invoice_matches():
    result = match(invoice(tax=D("80.00")))
    assert result.passed
    assert result.reason_codes == []
    assert result.expected_total == D("1080.00")


# --- R-14 missing PO ---


@pytest.mark.parametrize(("total", "codes"), [("500.00", []), ("500.01", [Code.MISSING_PO])])
def test_r14_po_needed_over_500(total, codes):
    extract = invoice(line(qty="1", price=total), po_number=None)
    assert three_way_match(extract, None, [], RULES).reason_codes == codes


def test_r14_t07_800_invoice_without_po():
    extract = invoice(line(qty="8"), po_number=None)
    assert three_way_match(extract, None, [], RULES).reason_codes == [Code.MISSING_PO]


def test_po_not_found_or_from_another_vendor():
    assert three_way_match(invoice(), None, [], RULES).reason_codes == [Code.PO_NOT_FOUND]
    assert match(invoice(), vendor_id=uuid.UUID(int=9)).reason_codes == [Code.PO_NOT_FOUND]


# --- R-15 price ---


def test_r15_t02_price_1_5pct_over_is_within_tolerance():
    # A second line keeps the whole invoice inside the tighter 1% limit of R-17.
    order = po(po_line(), po_line(2, "Standing desk", "4", "400.00"))
    extract = invoice(line(price="101.50"), line("Standing desk", "4", "400.00"))
    assert match(extract, order, [received(), received(2, "4")]).passed


def test_r15_t03_price_3pct_over_is_variance():
    result = match(invoice(line(price="103.00")))
    assert Code.PRICE_VARIANCE in result.reason_codes
    assert result.line_results[0].reason_codes == [Code.PRICE_VARIANCE]


@pytest.mark.parametrize(
    ("price", "po_price", "ok"),
    [
        ("102.00", "100.00", True),  # exactly 2%
        ("102.01", "100.00", False),
        ("98.00", "100.00", True),  # cheaper counts the same way
        ("97.99", "100.00", False),
        ("1005.00", "1000.00", True),  # $5 is less than 2%
        ("1005.01", "1000.00", False),
    ],
)
def test_r15_smaller_of_2pct_and_5_dollars(price, po_price, ok):
    assert price_within_tolerance(D(price), D(po_price), RULES) is ok


money = st.decimals(min_value=0, max_value=100_000, places=2)


@given(base=money, diff=money)
def test_r15_r17_tolerances_are_symmetric(base, diff):
    for within in (price_within_tolerance, total_within_tolerance):
        assert within(base + diff, base, RULES) == within(base - diff, base, RULES)


# --- R-16 quantity ---


def test_r16_t04_invoiced_12_received_10():
    result = match(invoice(line(qty="12")), po(po_line(qty="12")))
    assert result.reason_codes == [Code.QTY_EXCEEDS_RECEIPT]


def test_r16_nothing_received_yet():
    assert Code.QTY_EXCEEDS_RECEIPT in match(invoice(), grns=[]).reason_codes


def test_r16_partial_delivery_with_two_grns_adds_up():
    assert match(invoice(), grns=[received(qty="6"), received(qty="4")]).passed
    partial = match(invoice(), grns=[received(qty="6"), received(qty="3")])
    assert partial.reason_codes == [Code.QTY_EXCEEDS_RECEIPT]


def test_r16_quantity_billed_earlier_counts():
    result = match(invoice(line(qty="5")), po(po_line(qty_invoiced=D("6"))))
    assert result.reason_codes == [Code.QTY_EXCEEDS_RECEIPT]


def test_r16_one_po_line_split_over_two_invoice_lines():
    result = match(invoice(line(qty="6"), line(qty="6")))
    assert [item.reason_codes for item in result.line_results] == [[], [Code.QTY_EXCEEDS_RECEIPT]]


# --- R-17 total ---


@pytest.mark.parametrize(
    ("total", "expected", "ok"),
    [
        ("1010.00", "1000.00", True),  # exactly 1%
        ("1010.01", "1000.00", False),
        ("10025.00", "10000.00", True),  # $25 is less than 1%
        ("10025.01", "10000.00", False),
    ],
)
def test_r17_smaller_of_1pct_and_25_dollars(total, expected, ok):
    assert total_within_tolerance(D(total), D(expected), RULES) is ok


def test_r17_total_variance_only():
    # Each price is inside 2%, but together the invoice is 1.5% too high.
    assert match(invoice(line(price="101.50"))).reason_codes == [Code.TOTAL_VARIANCE]


def test_r17_different_currency_is_never_matched():
    result = match(invoice(currency="EUR"))
    assert result.reason_codes == [Code.TOTAL_VARIANCE]
    assert result.details["currency"] == {"invoice": "EUR", "po": "USD"}


# --- R-18 unordered items ---


@pytest.mark.parametrize("description", ["Shipping", "Discount", "Coffee machine", None])
def test_r18_line_not_on_po(description):
    extra = line(qty="1", price="20.00").model_copy(update={"description": description})
    result = match(invoice(line(), extra))
    assert Code.UNORDERED_ITEM in result.reason_codes
    assert result.line_results[1].po_line_id is None


def test_r18_sku_beats_description():
    order = po(
        po_line(1, "Office chair", sku="CHR-OFF"), po_line(2, "Office chair deluxe", sku="CHR-DLX")
    )
    result = match(invoice(line("Office chair (chr-dlx)")), order, [received(2)])
    assert result.passed
    assert result.line_results[0].po_line_no == 2


def test_r18_sku_must_be_a_whole_word():
    order = po(po_line(1, "Small box", sku="BOX"))
    assert Code.UNORDERED_ITEM in match(invoice(line("BOX-L pallet crate")), order).reason_codes


# --- R-19 PO exhausted ---


@pytest.mark.parametrize("status", ["closed", "fully_invoiced"])
def test_r19_closed_po(status):
    assert match(invoice(), po(status=status)).reason_codes == [Code.PO_EXHAUSTED]


def test_r19_second_invoice_on_fully_billed_po():
    result = match(invoice(), po(po_line(qty_invoiced=D("10"))))
    assert result.reason_codes == [Code.PO_EXHAUSTED, Code.QTY_EXCEEDS_RECEIPT]


# --- edge cases ---


def test_credit_note_is_never_matched():
    for po_number in ("PO-1", None):
        result = match(invoice(line(qty="-1"), po_number=po_number))
        assert result.reason_codes == [Code.TOTAL_VARIANCE]


def test_negative_line_on_a_positive_invoice_is_flagged():
    order = po(po_line(), po_line(2, "Standing desk", "5", "20.00"))
    result = match(
        invoice(line(), line("Standing desk", "-1", "20.00")), order, [received(), received(2)]
    )
    assert result.reason_codes == [Code.QTY_EXCEEDS_RECEIPT]


def test_zero_amount_invoice():
    zero = line(price="0")
    assert three_way_match(invoice(zero, po_number=None), None, [], RULES).passed
    assert Code.PRICE_VARIANCE in match(invoice(zero)).reason_codes


def test_line_without_quantity_or_price_is_never_matched():
    blank = line().model_copy(update={"qty": None, "unit_price": None})
    result = match(invoice(blank))
    assert {Code.PRICE_VARIANCE, Code.QTY_EXCEEDS_RECEIPT} <= set(result.reason_codes)


def test_r20_all_failures_are_listed_once():
    extract = invoice(line(qty="12", price="110.00"), line(qty="1", price="110.00"))
    assert match(extract).reason_codes == [
        Code.PRICE_VARIANCE,
        Code.QTY_EXCEEDS_RECEIPT,
        Code.TOTAL_VARIANCE,
    ]
