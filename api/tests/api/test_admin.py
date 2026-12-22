"""Spec 06 API: users, vendor editing (SD-3), error shape, action options and queues."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Vendor
from tests.api.test_workflow import checked
from tests.conftest import user_id
from tests.factories import TODAY
from tests.fake_llm import NO_EXPLANATION

NEW_USER = {
    "email": "New.Clerk@Demo.Local",
    "name": "New Clerk",
    "role": "clerk",
    "password": "long-enough-1",
}


async def audit_actions(session, entity_id) -> list[str]:
    rows = await session.scalars(
        select(AuditLog.action).where(AuditLog.entity_id == str(entity_id)).order_by(AuditLog.id)
    )
    return list(rows)


# --- users -------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["clerk", "approver", "manager"])
async def test_only_admin_manages_users(client, auth, role):
    assert (await client.get("/users", headers=auth(role))).status_code == 403
    assert (await client.post("/users", json=NEW_USER, headers=auth(role))).status_code == 403


async def test_admin_creates_user_who_can_log_in(client, auth, session):
    response = await client.post("/users", json=NEW_USER, headers=auth("admin"))
    assert response.status_code == 201
    user = response.json()
    assert (user["email"], user["role"], user["is_active"]) == (
        "new.clerk@demo.local",
        "clerk",
        True,
    )
    assert "password" not in str(user) and "hash" not in str(user)
    assert await audit_actions(session, user["id"]) == ["user.created"]
    login = {"email": "new.clerk@demo.local", "password": NEW_USER["password"]}
    assert (await client.post("/auth/login", json=login)).status_code == 200
    again = await client.post("/users", json=NEW_USER, headers=auth("admin"))
    assert (again.status_code, again.json()["code"]) == (409, "conflict")
    listed = (await client.get("/users", headers=auth("admin"))).json()
    assert len(listed) == 5


async def test_admin_changes_role_and_disables_user(client, auth, session):
    clerk = str(user_id("clerk"))
    response = await client.patch(
        f"/users/{clerk}",
        json={"role": "approver", "approval_limit": "2500"},
        headers=auth("admin"),
    )
    assert (response.status_code, response.json()["role"]) == (200, "approver")
    assert (
        await client.patch(f"/users/{clerk}", json={"is_active": False}, headers=auth("admin"))
    ).status_code == 200
    assert (await client.get("/auth/me", headers=auth("clerk"))).status_code == 401  # at once
    assert await audit_actions(session, clerk) == ["user.updated", "user.updated"]


async def test_admin_cannot_remove_own_access(client, auth):
    admin = str(user_id("admin"))
    for change in ({"is_active": False}, {"role": "clerk"}):
        response = await client.patch(f"/users/{admin}", json=change, headers=auth("admin"))
        assert response.status_code == 409


async def test_short_password_is_refused_with_field_message(client, auth):
    response = await client.post(
        "/users", json=NEW_USER | {"password": "short"}, headers=auth("admin")
    )
    body = response.json()
    assert (response.status_code, body["code"]) == (422, "invalid")
    assert body["message"].startswith("password:")


# --- vendors -------------------------------------------------------------------------------

NEW_VENDOR = {
    "name": "Harbor Supplies",
    "tax_id": "TX-NEW-1",
    "email": "ap@harbor.example.com",
    "bank_last4": "1234",
}


@pytest.mark.parametrize("role", ["clerk", "approver", "admin"])
async def test_only_manager_edits_vendors(client, auth, role):
    assert (await client.post("/vendors", json=NEW_VENDOR, headers=auth(role))).status_code == 403


async def test_manager_creates_vendor(client, auth, session):
    response = await client.post("/vendors", json=NEW_VENDOR, headers=auth("manager"))
    assert response.status_code == 201
    vendor = response.json()
    assert (vendor["status"], vendor["payment_terms_days"], vendor["hold_until"]) == (
        "active",
        30,
        None,
    )
    assert await audit_actions(session, vendor["id"]) == ["vendor.created"]
    again = await client.post("/vendors", json=NEW_VENDOR, headers=auth("manager"))
    assert again.status_code == 409


async def test_g03_full_account_number_is_refused(client, auth):
    response = await client.post(
        "/vendors", json=NEW_VENDOR | {"bank_last4": "12345678"}, headers=auth("manager")
    )
    assert response.status_code == 422


async def test_sd3_bank_change_sets_48h_hold(client, auth, session):
    vendor = await session.scalar(select(Vendor).order_by(Vendor.name).limit(1))
    new_digits = "0000" if vendor.bank_last4 != "0000" else "1111"
    response = await client.patch(
        f"/vendors/{vendor.id}", json={"bank_last4": new_digits}, headers=auth("manager")
    )
    assert response.status_code == 200
    hold = datetime.fromisoformat(response.json()["hold_until"])
    assert abs(hold - (datetime.now(UTC) + timedelta(hours=48))) < timedelta(minutes=5)
    assert await audit_actions(session, vendor.id) == ["vendor.bank_changed"]


async def test_other_vendor_change_sets_no_hold(client, auth, session):
    vendor = await session.scalar(select(Vendor).order_by(Vendor.name).limit(1))
    same = {"bank_last4": vendor.bank_last4, "payment_terms_days": 45}
    response = await client.patch(f"/vendors/{vendor.id}", json=same, headers=auth("manager"))
    assert (response.status_code, response.json()["hold_until"]) == (200, None)
    assert await audit_actions(session, vendor.id) == ["vendor.updated"]


# --- error shape ----------------------------------------------------------------------------


async def test_errors_have_code_and_message(client, auth):
    response = await client.get(
        "/invoices/00000000-0000-0000-0000-000000000000", headers=auth("clerk")
    )
    assert response.json() == {
        "code": "not_found",
        "message": "Invoice not found",
        "detail": "Invoice not found",
    }
    response = await client.get("/users")
    assert (response.status_code, response.json()["code"]) == (401, "unauthorized")


async def test_error_with_its_own_code_keeps_it(client, auth):
    from fastapi import HTTPException

    from app.errors import http_error

    exc = HTTPException(409, {"code": "DUPLICATE_FILE", "message": "Duplicate file: x.pdf"})
    response = await http_error(None, exc)  # type: ignore[arg-type]
    assert response.status_code == 409
    assert response.body.startswith(b'{"code":"duplicate_file","message":"Duplicate file: x.pdf"')


# --- action options and queues ----------------------------------------------------------------


def options(detail: dict) -> dict[str, tuple[bool, str | None]]:
    return {item["action"]: (item["allowed"], item["reason"]) for item in detail["actions"]}


@pytest.mark.usefixtures("background_session")
async def test_buttons_follow_backend_rules(client, auth, session):
    invoice = await checked(session, "PO-1037")  # $7,403.70, uploaded by the clerk
    url = f"/invoices/{invoice.id}"
    clerk = options((await client.get(url, headers=auth("clerk"))).json())
    assert clerk["approve"] == (False, "Your role cannot do this")
    approver = options((await client.get(url, headers=auth("approver"))).json())
    assert approver["approve"] == (False, "Over your $5,000 limit")
    assert approver["edit_fields"][0] is False
    manager = options((await client.get(url, headers=auth("manager"))).json())
    assert manager["approve"] == (True, None) and manager["reject"] == (True, None)
    assert (await client.get(url, headers=auth("clerk"))).json()["processing"] is False


@pytest.mark.usefixtures("background_session")
async def test_approval_queue_says_who_may_approve(client, auth, session):
    small = await checked(session)  # PO-1002, under $5,000
    large = await checked(session, "PO-1037")
    queue = {
        item["invoice"]["id"]: item
        for item in (await client.get("/approvals", headers=auth("approver"))).json()
    }
    assert queue[str(small.id)]["allowed"] is True
    assert (queue[str(large.id)]["allowed"], queue[str(large.id)]["reason"]) == (
        False,
        "Over your $5,000 limit",
    )
    assert (await client.get("/approvals", headers=auth("clerk"))).status_code == 403


@pytest.mark.usefixtures("background_session")
async def test_exception_queue_lists_urgent_first(client, auth, session, fake_llm):
    fake_llm(NO_EXPLANATION, NO_EXPLANATION)
    later = await checked(
        session, "PO-1002", price_factor="1.10", due_date=TODAY + timedelta(days=40)
    )
    urgent = await checked(
        session, "PO-1005", price_factor="1.10", due_date=TODAY + timedelta(days=1)
    )
    assert (later.is_urgent, urgent.is_urgent) == (False, True)  # R-31
    queue = (await client.get("/exceptions/queue", headers=auth("clerk"))).json()
    ids = [item["invoice"]["id"] for item in queue]
    assert ids.index(str(urgent.id)) < ids.index(str(later.id))
    reasons = {e["reason_code"] for e in queue[ids.index(str(later.id))]["exceptions"]}
    assert "PRICE_VARIANCE" in reasons
    assert options(queue[0])["dispute"] == (True, None)
    assert options(queue[0])["accept"] == (False, "Your role cannot do this")  # manager only
