"""Wipe demo operational data and re-seed reference + bank demo invoices (spec 10).

Run locally (dev branch):
    uv run python -m scripts.reset_demo

Run against Neon production branch before a live demo:
    ALLOW_PRODUCTION=1 uv run python -m scripts.reset_demo

Respects G-19: `audit_log` is append-only and is never truncated; instead a `demo.reset` audit
entry is appended. Reference tables (users, vendors, POs, GRNs) are preserved and re-seeded.
"""

import asyncio
import sys

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_engine, get_sessionmaker
from app.models import (
    Approval,
    BankStatement,
    BankTransaction,
    EmailDraftRow,
    Invoice,
    InvoiceException,
    InvoiceFile,
    InvoiceLine,
    MatchResultRow,
)
from app.models.enums import ActorType
from app.services import audit
from scripts.guard import refuse_production
from scripts.seed import seed
from scripts.seed_demo_invoices import create_demo_invoices

# Ordered child -> parent so foreign keys clear cleanly.
# `AgentRun` is kept (with invoice_id nulled via ON DELETE SET NULL or kept intact) so monthly AI
# spend tracking (G-15) is never bypassed by a demo reset.
OPERATIONAL_TABLES = (
    BankTransaction,
    BankStatement,
    Approval,
    EmailDraftRow,
    InvoiceException,
    MatchResultRow,
    InvoiceLine,
    InvoiceFile,
    Invoice,
)
CHECKPOINT_SCHEMA = "langgraph"
CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


async def _clear_checkpoints(session: AsyncSession) -> None:
    """Clear LangGraph checkpoint rows in the `langgraph` schema if initialized."""
    for name in CHECKPOINT_TABLES:
        qualified = f"{CHECKPOINT_SCHEMA}.{name}"
        exists = await session.scalar(
            text("SELECT to_regclass(:table_name)"), {"table_name": qualified}
        )
        if exists:
            await session.execute(text(f"DELETE FROM {qualified}"))


async def reset_demo(session: AsyncSession, *, with_bank_invoices: bool = True) -> dict[str, int]:
    """Delete operational rows, clear checkpoints, and re-seed demo data inside caller's session."""
    deleted: dict[str, int] = {}
    for model in OPERATIONAL_TABLES:
        result = await session.execute(delete(model))
        deleted[model.__tablename__] = result.rowcount or 0
    await _clear_checkpoints(session)

    await seed(session)
    demo_added = await create_demo_invoices(session, reset=False) if with_bank_invoices else 0

    await audit.log(
        session,
        ActorType.SYSTEM,
        None,
        "system",
        "demo",
        "demo.reset",
        after={"deleted": deleted, "demo_invoices_seeded": demo_added},
    )
    await session.flush()
    return deleted | {"demo_invoices_seeded": demo_added}


async def main(*, with_bank_invoices: bool = True) -> None:
    refuse_production(get_settings().database_url)
    async with get_sessionmaker()() as session:
        summary = await reset_demo(session, with_bank_invoices=with_bank_invoices)
        await session.commit()
    await get_engine().dispose()
    print(f"Demo reset complete: {summary}")


if __name__ == "__main__":
    no_bank = "--no-bank-invoices" in sys.argv
    asyncio.run(main(with_bank_invoices=not no_bank), loop_factory=asyncio.SelectorEventLoop)
