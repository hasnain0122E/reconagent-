import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.db import get_session
from app.main import app


class FakeSession:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def execute(self, *_args, **_kwargs):
        if self.fail:
            raise ConnectionError("db down")


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_health_ok_when_db_up():
    app.dependency_overrides[get_session] = lambda: FakeSession()
    try:
        async with _client() as c:
            r = await c.get("/health")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": True}


async def test_health_db_false_when_db_down():
    app.dependency_overrides[get_session] = lambda: FakeSession(fail=True)
    try:
        async with _client() as c:
            r = await c.get("/health")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": False}


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.jwt_expire_minutes == 480
    assert s.monthly_ai_budget_usd == 20


def test_cors_origins_parsed():
    s = Settings(_env_file=None, cors_origins="http://a.com, http://b.com")
    assert s.cors_origin_list == ["http://a.com", "http://b.com"]


def test_database_url_uses_psycopg_driver():
    s = Settings(_env_file=None, database_url="postgresql://u:p@h/db")
    assert s.database_url == "postgresql+psycopg://u:p@h/db"


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
async def test_health_against_real_db():
    async with _client() as c:
        r = await c.get("/health")
    assert r.json() == {"status": "ok", "db": True}
