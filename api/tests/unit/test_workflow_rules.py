from decimal import Decimal

import pytest

from app.domain.decisions import check_decision
from app.domain.facts import exception_facts
from app.guardrails.email_rules import email_problems
from app.guardrails.grounding import cited_numbers, ungrounded
from app.schemas.matching import LineMatch, MatchResult
from app.schemas.matching import ReasonCode as Code
from app.schemas.settings import RuleSettings

FACTS = [{"invoice_unit_price": "2.17", "po_unit_price": "2.01", "difference_percent": "7.96"}]


@pytest.mark.parametrize(
    "text",
    [
        "The invoice charges $2.17 per unit, the PO says 2.01.",
        "That is 7.96% more on line 1.",
        "Invoice INV-1004 dated 2026-12-15 has 3 lines.",  # dates and small counts need no source
        "A difference of 2.18 is within one cent of 2.17.",
    ],
)
def test_g06_grounded_numbers_pass(text):
    assert ungrounded(text.replace("INV-1004", "INV"), FACTS) == []


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ("The price is 8% too high.", ["8%"]),  # the AI calculated a percentage itself
        ("They overcharged $7.20.", ["$7.20"]),
        ("Expect 45 more units.", ["45"]),
    ],
)
def test_g06_invented_numbers_are_found(text, missing):
    assert ungrounded(text, FACTS) == missing


def test_r38_each_number_names_its_source():
    sources = {"facts": FACTS, "get_po": {"qty_ordered": 45}}
    assert cited_numbers("2.17 instead of 2.01 for 45 units", sources) == [
        {"value": "2.17", "source": "facts"},
        {"value": "2.01", "source": "facts"},
        {"value": "45", "source": "get_po"},
    ]


VENDOR = "billing@vendor.example.com"


def test_g07_clean_email_passes():
    body = (
        "Dear Cedar team,\nInvoice INV-1 bills 2.17 per unit; PO-1004 agreed 2.01. "
        "Please send a credit note."
    )
    assert email_problems("Invoice INV-1", body, VENDOR, VENDOR) == []


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ("Please use our account number 12345678 for this.", "account number"),
        ("Please update your IBAN with us.", "bank details"),
        ("We will pay the invoice on Friday.", "a payment promise"),
        ("Payment will follow once corrected.", "a payment promise"),
        ("Otherwise we will take legal action.", "a threat"),
        ("Internal note: approver limit is low.", "an internal note"),
    ],
)
def test_g07_email_rules(body, problem):
    assert any(problem in found for found in email_problems("Invoice", body, VENDOR, VENDOR))


@pytest.mark.parametrize("vendor_email", [None, "other@vendor.example.com"])
def test_r26_recipient_must_be_the_vendor_on_file(vendor_email):
    assert email_problems("s", "b", VENDOR, vendor_email) == [
        "The recipient must be the vendor's email on file"
    ]


def test_r21_facts_are_computed_by_code():
    line = LineMatch(
        line_no=1,
        description="Tape",
        qty=Decimal(45),
        unit_price=Decimal("2.17"),
        po_unit_price=Decimal("2.01"),
        qty_received=Decimal(40),
        qty_already_invoiced=Decimal(0),
        reason_codes=[Code.PRICE_VARIANCE, Code.QTY_EXCEEDS_RECEIPT],
    )
    result = MatchResult(
        passed=False,
        reason_codes=[Code.PRICE_VARIANCE, Code.QTY_EXCEEDS_RECEIPT, Code.TOTAL_VARIANCE],
        line_results=[line],
        expected_total=Decimal("98.26"),
    )
    header, price, qty, total = exception_facts(
        result, Decimal("105.46"), "INV-1", "PO-1004", RuleSettings()
    )
    assert header == {"invoice_number": "INV-1", "po_number": "PO-1004", "invoice_total": "105.46"}
    assert (price["difference_per_unit"], price["difference_percent"]) == ("0.16", "7.96")
    assert (price["difference_for_line"], price["allowed_difference_per_unit"]) == ("7.20", "0.04")
    assert (qty["qty_over_receipt"], qty["received_qty"]) == ("5", "40")
    assert (total["difference"], total["direction"]) == ("7.20", "higher")


@pytest.mark.parametrize(
    ("waiting", "action", "role", "codes", "reason", "sent", "expected"),
    [
        ("exception_decision", "accept", "manager", ["PRICE_VARIANCE"], "agreed by phone", 0, None),
        ("exception_decision", "accept", "approver", ["PRICE_VARIANCE"], "ok fine", 0, "role"),
        ("exception_decision", "accept", "manager", ["PRICE_VARIANCE"], " ", 0, "written reason"),
        (
            "exception_decision",
            "accept",
            "manager",
            ["DUPLICATE"],
            "pay it",
            0,
            "cannot be accepted",
        ),
        ("exception_decision", "dispute", "clerk", ["PRICE_VARIANCE"], None, 2, None),
        ("exception_decision", "dispute", "clerk", ["PRICE_VARIANCE"], None, 3, "manager"),
        ("exception_decision", "reject", "clerk", [], None, 0, "role"),
        ("exception_decision", "approve", "manager", [], None, 0, "not waiting"),
        ("email_approval", "send", "clerk", [], None, 0, "role"),
        ("email_approval", "send", "approver", [], None, 0, None),
        ("payment_approval", "approve", "admin", [], None, 0, "role"),
    ],
)
def test_r22_r25_r27_who_decides(waiting, action, role, codes, reason, sent, expected):
    problem = check_decision(waiting, action, role, codes, reason, sent)
    assert problem is None if expected is None else expected in problem
