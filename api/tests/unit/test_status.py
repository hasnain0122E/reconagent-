import re
from pathlib import Path

import pytest

from app.domain.status import ALLOWED_TRANSITIONS, can_transition, status_after_checks
from app.models.enums import InvoiceStatus as S
from app.schemas.matching import ReasonCode as Code

APP = Path(__file__).resolve().parents[2] / "app"


def test_main_path_is_allowed():
    path = [S.RECEIVED, S.EXTRACTED, S.MATCHED, S.PENDING_APPROVAL, S.APPROVED_FOR_PAYMENT, S.PAID]
    assert all(can_transition(a, b) for a, b in zip(path, path[1:], strict=False))


def test_every_status_has_a_rule():
    assert set(ALLOWED_TRANSITIONS) == set(S)


@pytest.mark.parametrize("status", [S.PAID, S.REJECTED])
def test_final_statuses(status):
    assert not any(can_transition(status, new) for new in S)


def test_r28_approval_only_after_pending_approval():
    assert [s for s in S if can_transition(s, S.APPROVED_FOR_PAYMENT)] == [S.PENDING_APPROVAL]
    assert {s for s in S if can_transition(s, S.PENDING_APPROVAL)} == {S.MATCHED, S.EXCEPTION}


def test_r35_only_approved_invoices_can_be_paid():
    assert [s for s in S if can_transition(s, S.PAID)] == [S.APPROVED_FOR_PAYMENT]


@pytest.mark.parametrize(
    ("codes", "status"),
    [
        ([], S.MATCHED),
        ([Code.PRICE_VARIANCE], S.EXCEPTION),
        ([Code.DUPLICATE], S.EXCEPTION),
        ([Code.MISSING_PO, Code.UNKNOWN_VENDOR], S.UNKNOWN_VENDOR),
        ([Code.VENDOR_BLOCKED, Code.PRICE_VARIANCE], S.ON_HOLD),
    ],
)
def test_r10_r11_r20_status_after_checks(codes, status):
    assert status_after_checks(codes) == status


def test_status_is_only_assigned_in_transition_status():
    """Hard rule 3 in CLAUDE.md."""
    pattern = re.compile(r"\binvoice\.status\s*=[^=]")
    hits = [
        path.relative_to(APP).as_posix()
        for path in APP.rglob("*.py")
        for _ in pattern.findall(path.read_text(encoding="utf-8"))
    ]
    assert hits == ["services/matching_service.py"]
