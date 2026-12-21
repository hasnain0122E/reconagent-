import inspect
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.models.enums import ActorType
from app.services import audit


async def _log(session):
    return await audit.log(
        session, ActorType.SYSTEM, None, "invoice", "1", "test", after={"total": Decimal("1.10")}
    )


async def test_g19_log_inserts_a_row(session):
    row = await _log(session)
    assert row.id is not None
    assert row.created_at is not None
    assert row.after == {"total": "1.10"}  # money stays exact, never a float


def test_g19_audit_service_is_insert_only():
    functions = [
        name
        for name, member in inspect.getmembers(audit, inspect.isfunction)
        if member.__module__ == audit.__name__
    ]
    assert functions == ["log"]


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"],
)
async def test_g19_database_blocks_changes(session, statement):
    await _log(session)
    with pytest.raises(ProgrammingError, match="append-only"):
        await session.execute(text(statement))
