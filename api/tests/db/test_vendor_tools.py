import pytest
from sqlalchemy import select

from app.models import AuditLog
from app.models.enums import Role
from app.tools.context import ToolContext, ToolDenied
from app.tools.vendor_tools import get_vendor_candidates
from tests.conftest import user_id


def _context(session, role: Role) -> ToolContext:
    return ToolContext(session, user_id(role), role, "extraction")


async def test_candidates_are_the_best_five_and_audited(session):
    context = _context(session, Role.CLERK)
    found = await get_vendor_candidates(context, name="BrightPak")
    assert len(found) == 5
    assert {row["name"] for row in found[:2]} == {"BrightPak Ltd", "Bright Pak Limited"}
    scores = [row["score"] for row in found]
    assert scores == sorted(scores, reverse=True)
    assert context.results == [found]
    row = (await session.scalars(select(AuditLog))).one()
    assert (row.actor_type, row.actor_id, row.action) == ("agent", "extraction", "tool.call")


async def test_exact_tax_id_comes_first(session):
    found = await get_vendor_candidates(_context(session, Role.CLERK), name="BrightPak Ltd")
    tax_id = found[0]["tax_id"]
    first = (await get_vendor_candidates(_context(session, Role.CLERK), "Zzz", tax_id))[0]
    assert (first["tax_id"], first["score"]) == (tax_id, 100.0)


async def test_g10_tool_checks_the_users_role(session):
    with pytest.raises(ToolDenied):
        await get_vendor_candidates(_context(session, Role.ADMIN), name="BrightPak")
    assert (await session.scalars(select(AuditLog))).one().action == "tool.denied"
