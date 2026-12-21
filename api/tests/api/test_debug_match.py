from sqlalchemy import func, select

from app.models import Invoice

BODY = {
    "vendor_name": "Nobody Inc",
    "invoice_number": "X-1",
    "invoice_date": "2026-12-01",
    "lines": [{"description": "Consulting", "qty": 1, "unit_price": "800.00"}],
    "total": "800.00",
}


async def test_debug_match_returns_result_and_saves_nothing(client, session, auth):
    response = await client.post("/debug/match", json=BODY, headers=auth("admin"))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "UNKNOWN_VENDOR"
    assert set(body["result"]["reason_codes"]) == {
        "UNKNOWN_VENDOR",
        "LOW_CONFIDENCE",
        "MISSING_PO",
    }
    assert await session.scalar(select(func.count()).select_from(Invoice)) == 0


async def test_debug_match_is_admin_only(client, auth):
    for role in ("clerk", "approver", "manager"):
        response = await client.post("/debug/match", json=BODY, headers=auth(role))
        assert response.status_code == 403
