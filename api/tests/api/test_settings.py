import pytest
from sqlalchemy import select

from app.models import AuditLog
from tests.conftest import user_id

DEFAULTS = {
    "price_tolerance_pct": "0.02",
    "price_tolerance_abs": "5",
    "total_tolerance_pct": "0.01",
    "total_tolerance_abs": "25",
    "po_required_over": "500",
    "approver_limit": "5000",
    "dual_approval_over": "20000",
    "near_dup_days": 7,
    "bank_date_window_days": 5,
    "unpaid_alert_days": 10,
    "max_dispute_emails": 3,
}


async def _audit_rows(session):
    query = select(AuditLog).where(AuditLog.entity == "settings")
    return list(await session.scalars(query))


async def test_settings_defaults(client, auth):
    response = await client.get("/settings", headers=auth("clerk"))
    assert response.status_code == 200
    body = response.json()
    assert "monthly_ai_budget_usd" in body
    assert {key: body[key] for key in DEFAULTS} == DEFAULTS


@pytest.mark.parametrize("role", ["clerk", "approver", "manager"])
async def test_only_admin_can_change_settings(client, session, auth, role):
    response = await client.put("/settings", json={"near_dup_days": 9}, headers=auth(role))
    assert response.status_code == 403
    assert await _audit_rows(session) == []


async def test_g19_admin_change_is_saved_and_audited(client, session, auth):
    changes = {"near_dup_days": 9, "approver_limit": "7500.50", "price_tolerance_abs": "5"}
    response = await client.put("/settings", json=changes, headers=auth("admin"))
    assert response.status_code == 200

    body = (await client.get("/settings", headers=auth("clerk"))).json()
    assert (body["near_dup_days"], body["approver_limit"]) == (9, "7500.50")
    assert body["total_tolerance_abs"] == "25"  # untouched

    [row] = await _audit_rows(session)
    assert row.actor_id == str(user_id("admin"))
    # price_tolerance_abs was sent but did not change, so it is not in the audit row.
    assert row.before == {"approver_limit": "5000", "near_dup_days": 7}
    assert row.after == {"approver_limit": "7500.50", "near_dup_days": 9}


@pytest.mark.parametrize(
    "changes",
    [
        {"near_dup_days": -1},
        {"price_tolerance_pct": "2"},
        {"approver_limit": "10.001"},
        {"unknown_key": 1},
        {"approver_limit": "30000"},  # above dual_approval_over
    ],
)
async def test_invalid_settings_are_rejected(client, session, auth, changes):
    response = await client.put("/settings", json=changes, headers=auth("admin"))
    assert response.status_code == 422
    assert await _audit_rows(session) == []
