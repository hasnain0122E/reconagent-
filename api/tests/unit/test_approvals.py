import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.approvals import (
    ApprovalInvoice,
    ApprovalUser,
    PriorApproval,
    approval_limit_for,
    can_approve,
)
from tests.unit.builders import RULES, D

CLERK = ApprovalUser(uuid.UUID(int=1), "clerk")
APPROVER = ApprovalUser(uuid.UUID(int=2), "approver")
MANAGER = ApprovalUser(uuid.UUID(int=3), "manager")
ADMIN = ApprovalUser(uuid.UUID(int=4), "admin")
MANAGER_2 = ApprovalUser(uuid.UUID(int=5), "manager")
NOW = datetime(2026, 12, 21, tzinfo=UTC)


def bill(total="1000", **changes) -> ApprovalInvoice:
    base = ApprovalInvoice(D(total), "PENDING_APPROVAL", uploaded_by=CLERK.id)
    return replace(base, **changes)


def decide(user, invoice, *prior):
    return can_approve(user, invoice, prior, RULES, NOW)


@pytest.mark.parametrize("user", [CLERK, ADMIN])
def test_r29_clerk_and_admin_cannot_approve(user):
    assert not decide(user, bill(uploaded_by=None)).allowed


@pytest.mark.parametrize("status", ["RECEIVED", "EXCEPTION", "ON_HOLD", "PAID", "REJECTED"])
def test_r28_only_matched_or_accepted_invoices(status):
    assert not decide(MANAGER, bill(status=status)).allowed
    assert decide(MANAGER, bill(status="MATCHED")).allowed


@pytest.mark.parametrize(("total", "allowed"), [("5000.00", True), ("5000.01", False)])
def test_r29_approver_limit(total, allowed):
    assert decide(APPROVER, bill(total)).allowed is allowed


def test_r29_t10_approver_cannot_approve_7500_but_manager_can():
    decision = decide(APPROVER, bill("7500"))
    assert (decision.allowed, decision.reason) == (False, "Over your $5,000 limit")
    assert decide(MANAGER, bill("7500")).allowed


def test_r29_limit_on_the_user_wins_over_the_setting():
    junior = replace(APPROVER, approval_limit=D("250.50"))
    assert decide(junior, bill("300")).reason == "Over your $250.50 limit"
    limits = [approval_limit_for(user, RULES) for user in (CLERK, APPROVER, junior, MANAGER, ADMIN)]
    assert limits == [0, D("5000"), D("250.50"), None, 0]


def test_sd1_t09_uploader_and_editor_cannot_approve():
    assert decide(MANAGER, bill(uploaded_by=MANAGER.id)).reason == "You uploaded this invoice"
    assert decide(MANAGER, bill(last_edited_by=MANAGER.id)).reason == "You edited this invoice"


def test_sd2_t11_25000_needs_approver_then_manager():
    invoice = bill("25000")
    assert not decide(MANAGER, invoice).allowed  # wrong order

    first = decide(APPROVER, invoice)
    assert (first.allowed, first.needs_second, first.level) == (True, True, 1)

    approved = PriorApproval(APPROVER.id, "approve")
    assert not decide(APPROVER, invoice, approved).allowed
    another_approver = replace(APPROVER, id=uuid.UUID(int=9))
    assert not decide(another_approver, invoice, approved).allowed
    second = decide(MANAGER, invoice, approved)
    assert (second.allowed, second.needs_second, second.level) == (True, False, 2)


@pytest.mark.parametrize(("total", "two"), [("20000.00", False), ("20000.01", True)])
def test_sd2_starts_above_20000(total, two):
    assert decide(MANAGER, bill(total)).allowed is not two


def test_sd2_same_person_never_counts_twice():
    promoted = PriorApproval(MANAGER.id, "approve")
    assert decide(MANAGER, bill("25000"), promoted).reason == "You already approved this invoice"
    assert decide(MANAGER_2, bill("25000"), promoted).allowed


def test_sd2_a_rejection_does_not_count_as_first_approval():
    assert not decide(MANAGER, bill("25000"), PriorApproval(APPROVER.id, "reject")).allowed


def test_sd3_vendor_hold_blocks_until_it_ends():
    assert not decide(MANAGER, bill(vendor_hold_until=NOW + timedelta(hours=1))).allowed
    assert decide(MANAGER, bill(vendor_hold_until=NOW - timedelta(hours=1))).allowed


def test_nothing_to_pay_cannot_be_approved():
    assert not decide(MANAGER, bill(total="-10")).allowed
    assert not decide(MANAGER, replace(bill(), total=None)).allowed
