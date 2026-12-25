from datetime import timedelta

import jwt
import pytest

from app.auth.security import create_access_token
from scripts.seed import DEMO_PASSWORD
from tests.conftest import user_id

ROLES = ["clerk", "approver", "manager", "admin"]


async def _login(client, email, password):
    return await client.post("/auth/login", json={"email": email, "password": password})


@pytest.mark.parametrize("role", ROLES)
async def test_login_ok(client, role):
    response = await _login(client, f"{role}@demo.local", DEMO_PASSWORD)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "user"}
    assert set(body["user"]) == {"id", "name", "role"}
    assert body["user"]["role"] == role

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    me = await client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == f"{role}@demo.local"


@pytest.mark.parametrize(
    ("email", "password"),
    [("clerk@demo.local", "wrong"), ("nobody@demo.local", DEMO_PASSWORD)],
)
async def test_login_bad_credentials_give_same_401(client, email, password):
    response = await _login(client, email, password)
    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong email or password"


async def test_inactive_user_is_locked_out_at_once(client, session, auth, get_user):
    headers = auth("clerk")
    assert (await client.get("/auth/me", headers=headers)).status_code == 200
    (await get_user("clerk")).is_active = False
    await session.flush()
    assert (await client.get("/auth/me", headers=headers)).status_code == 401
    assert (await _login(client, "clerk@demo.local", DEMO_PASSWORD)).status_code == 401


def _expired() -> str:
    return create_access_token(user_id("clerk"), "clerk", timedelta(seconds=-1))


def _wrong_key() -> str:
    claims = {"sub": str(user_id("admin")), "role": "admin", "exp": 9999999999}
    return jwt.encode(claims, "another-secret-" + "y" * 32, algorithm="HS256")


def _unsigned() -> str:
    claims = {"sub": str(user_id("admin")), "role": "admin", "exp": 9999999999}
    return jwt.encode(claims, None, algorithm="none")


@pytest.mark.parametrize("make_token", [_expired, _wrong_key, _unsigned, lambda: "garbage"])
async def test_g18_bad_tokens_are_rejected(client, make_token):
    headers = {"Authorization": f"Bearer {make_token()}"}
    assert (await client.get("/auth/me", headers=headers)).status_code == 401


@pytest.mark.parametrize("path", ["/auth/me", "/settings", "/vendors", "/purchase-orders/PO-1001"])
async def test_g18_login_is_required(client, path):
    assert (await client.get(path)).status_code == 401


async def test_role_comes_from_database_not_token(client):
    forged_role = create_access_token(user_id("clerk"), "admin")
    headers = {"Authorization": f"Bearer {forged_role}"}
    response = await client.put("/settings", json={"near_dup_days": 9}, headers=headers)
    assert response.status_code == 403


async def test_login_rate_limit_after_five_failures(client):
    email = "clerk@demo.local"
    for _ in range(5):
        res = await _login(client, email, "wrong-password")
        assert res.status_code == 401

    blocked = await _login(client, email, DEMO_PASSWORD)
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "too_many_requests"
    assert int(blocked.headers["retry-after"]) >= 1

    # Another email can still sign in normally.
    other = await _login(client, "manager@demo.local", DEMO_PASSWORD)
    assert other.status_code == 200
