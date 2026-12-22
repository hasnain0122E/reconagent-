"""Invoices APPROVED_FOR_PAYMENT for the bank reconciliation demo and tests (spec 07).

Demo and testing only: these invoices are written directly, without upload and approval.

    uv run python -m scripts.seed_demo_invoices           # add the ones that are missing
    uv run python -m scripts.seed_demo_invoices --reset   # delete them and add them again
    uv run python -m scripts.seed_demo_invoices --csv     # also rewrite data/seed/bank_sample.csv

data/seed/bank_sample.csv is built from them: one line for each case spec 07 lists.
"""

import asyncio
import csv
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_engine, get_sessionmaker
from app.models import Approval, Invoice, Vendor
from app.models.enums import ActorType, ApprovalDecision, InvoiceStatus
from app.services import audit
from scripts.guard import refuse_production
from scripts.seed import SEED_DIR, seed_id

APPROVED_AT = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
CLERK = seed_id("user", "clerk@demo.local")
MANAGER = seed_id("user", "manager@demo.local")

# invoice number, vendor code, total, due date
DEMO_INVOICES: list[tuple[str, str, str, date]] = [
    ("BNK-1001", "V015", "1250.37", date(2026, 12, 10)),  # exact amount + reference
    ("BNK-1002", "V003", "845.60", date(2026, 12, 12)),  # exact amount, 3 days from due date
    ("BNK-1003", "V014", "310.25", date(2026, 12, 5)),  # these three: one combined payment
    ("BNK-1004", "V014", "1120.50", date(2026, 12, 5)),
    ("BNK-1005", "V014", "469.75", date(2026, 12, 5)),
    ("BNK-1006", "V009", "675.00", date(2026, 12, 14)),  # paid $3 too much: no match
    ("BNK-1007", "V005", "540.00", date(2026, 12, 15)),  # these two: same amount, same days
    ("BNK-1008", "V002", "540.00", date(2026, 12, 16)),
]

# date, amount, reference, counterparty: what each line must become is in the comment.
BANK_SAMPLE: list[tuple[str, str, str, str]] = [
    ("2026-12-14", "-1250.37", "Payment BNK-1001", "OAKRIDGE FURNITURE"),  # matched
    ("2026-12-15", "-845.60", "Supplier payment", "NORTHWIND PAPER"),  # suggested: date window
    ("2026-12-16", "-1900.50", "Batch payment DEC", "SILVERLINE LOGISTICS"),  # suggested: 3 inv.
    ("2026-12-16", "-678.00", "Payment BNK-1006", "LAKESIDE ELECTRICAL"),  # unmatched: near
    ("2026-12-17", "-2399.99", "Card purchase", "OFFICE DEPOT 1123"),  # unmatched: unknown
    ("2026-12-18", "-540.00", "Invoice payment", "AP PAYMENTS"),  # suggested: 2 candidates
]


def invoice_id(number: str) -> Any:
    return seed_id("demo-invoice", number)


async def create_demo_invoices(session: AsyncSession, reset: bool = False) -> int:
    """Add the demo invoices that are missing (all of them with reset). Returns how many."""
    ids = [invoice_id(number) for number, *_ in DEMO_INVOICES]
    if reset:
        await session.execute(delete(Invoice).where(Invoice.id.in_(ids)))
    names = {row.id: row.name for row in await session.execute(select(Vendor.id, Vendor.name))}
    added = 0
    for number, vendor_code, total, due in DEMO_INVOICES:
        vendor_id = seed_id("vendor", vendor_code)
        row = {
            "id": invoice_id(number),
            "vendor_id": vendor_id,
            "vendor_name": names[vendor_id],
            "invoice_number": number,
            "invoice_date": date(2026, 11, 20),
            "due_date": due,
            "currency": "USD",
            "subtotal": Decimal(total),
            "tax": Decimal(0),
            "total": Decimal(total),
            "status": InvoiceStatus.APPROVED_FOR_PAYMENT,
            "uploaded_by": CLERK,
        }
        inserted = await session.execute(
            insert(Invoice).values(row).on_conflict_do_nothing().returning(Invoice.id)
        )
        if inserted.scalar() is None:
            continue
        session.add(
            Approval(
                invoice_id=row["id"],
                approver_id=MANAGER,
                level=1,
                decision=ApprovalDecision.APPROVE,
                comment="Demo invoice for bank reconciliation",
                created_at=APPROVED_AT,
            )
        )
        await audit.log(
            session,
            ActorType.SYSTEM,
            None,
            "invoice",
            row["id"],
            "invoice.demo_seeded",
            after={"status": InvoiceStatus.APPROVED_FOR_PAYMENT, "total": total},
        )
        added += 1
    await session.flush()
    return added


def write_bank_sample() -> None:
    with (SEED_DIR / "bank_sample.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["date", "amount", "reference", "counterparty"])
        writer.writerows(BANK_SAMPLE)


async def main(reset: bool) -> None:
    refuse_production(get_settings().database_url)
    async with get_sessionmaker()() as session:
        added = await create_demo_invoices(session, reset)
        await session.commit()
    await get_engine().dispose()
    print(f"Demo invoices added: {added} of {len(DEMO_INVOICES)}")


if __name__ == "__main__":
    if "--csv" in sys.argv:
        write_bank_sample()
        print(f"Wrote {SEED_DIR / 'bank_sample.csv'}")
    asyncio.run(main("--reset" in sys.argv), loop_factory=asyncio.SelectorEventLoop)
