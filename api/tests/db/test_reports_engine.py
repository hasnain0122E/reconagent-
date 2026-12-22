"""G-13: reports read through the SELECT-only role, and that role cannot write."""

from datetime import date

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import READONLY_ROLE, Settings, get_settings
from app.services import reports
from tests.conftest import to_text

TODAY = date(2026, 12, 22)


@pytest.fixture
async def readonly(database_url):
    """The reports engine exactly as the app builds it, on this run's test database."""
    url = Settings(
        database_url=to_text(database_url), reports_db_password=get_settings().reports_db_password
    ).reports_url
    engine = create_async_engine(url, poolclass=NullPool)
    async with AsyncSession(engine) as session:
        yield session
    await engine.dispose()


def test_g13_reports_url_logs_in_as_the_readonly_role():
    settings = Settings(
        database_url="postgresql://app:secret@ep-x.neon.tech/neondb?sslmode=require",
        reports_db_password="ro-pass",
    )
    assert settings.reports_url == (
        f"postgresql+psycopg://{READONLY_ROLE}:ro-pass@ep-x.neon.tech/neondb?sslmode=require"
    )
    explicit = Settings(reports_database_url="postgresql://other@host/db")
    assert explicit.reports_url == "postgresql+psycopg://other@host/db"
    assert Settings(database_url="postgresql://app@h/db", reports_db_password="").reports_url == ""


async def test_g13_insert_through_the_reports_engine_fails(readonly):
    insert = text("INSERT INTO settings (key, value) VALUES ('x', '1')")
    with pytest.raises(DBAPIError) as caught:
        await readonly.execute(insert)  # the role's transactions are read-only by default
    assert isinstance(caught.value.orig, psycopg.errors.ReadOnlySqlTransaction)
    await readonly.rollback()
    # With the read-only default turned off, the missing grant still stops it.
    await readonly.execute(text("SET TRANSACTION READ WRITE"))
    with pytest.raises(DBAPIError) as caught:
        await readonly.execute(insert)
    assert isinstance(caught.value.orig, psycopg.errors.InsufficientPrivilege)
    assert "permission denied" in str(caught.value.orig)


async def test_g13_every_report_runs_on_the_readonly_role(readonly):
    """Each fixed query only touches tables the role may read."""
    dashboard = await reports.dashboard(readonly, TODAY)
    assert [bucket["bucket"] for bucket in dashboard["aging"]] == ["0-30", "31-60", "61-90", "90+"]
    await reports.aging_rows(readonly, TODAY)
    await reports.exception_rows(readonly, "PRICE_VARIANCE", "oak", TODAY, TODAY)
    await reports.invoice_rows(readonly, "PAID", "oak", TODAY, TODAY)
    vendors = await reports.vendor_rows(readonly, TODAY, None, 3)
    assert isinstance(vendors, list)
    await reports.cost_rows(readonly, "2026-12", TODAY)
    await reports.agent_run_rows(readonly, "insights", "ok")
