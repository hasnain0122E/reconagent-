"""Load demo users and data/seed/*.csv. Safe to run again: existing rows are left alone.

Run: uv run python -m scripts.seed
"""

import asyncio
import csv
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import hash_password
from app.config import get_settings
from app.db import get_engine, get_sessionmaker
from app.models import Base, GoodsReceipt, GRNLine, POLine, PurchaseOrder, User, Vendor
from app.models.enums import Role
from scripts.guard import refuse_production

SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"
DEMO_PASSWORD = "Demo123!"  # Demo only, documented in README.md
DEMO_USERS = [
    ("clerk@demo.local", "Casey Clerk", Role.CLERK),
    ("approver@demo.local", "Alex Approver", Role.APPROVER),
    ("manager@demo.local", "Morgan Manager", Role.MANAGER),
    ("admin@demo.local", "Ari Admin", Role.ADMIN),
]
SEEDED: list[type[Base]] = [User, Vendor, PurchaseOrder, POLine, GoodsReceipt, GRNLine]
_NAMESPACE = uuid.UUID("5f0c2c1e-6d5c-4b8e-9a55-0d6c2f0f7a11")


def seed_id(*parts: object) -> uuid.UUID:
    """Same natural key, same UUID. This is what makes the seed repeatable."""
    return uuid.uuid5(_NAMESPACE, ":".join(str(part) for part in parts))


def _read(name: str) -> list[dict[str, str]]:
    with (SEED_DIR / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _user_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": seed_id("user", email),
            "email": email,
            "name": name,
            "role": role,
            "password_hash": hash_password(DEMO_PASSWORD),
        }
        for email, name, role in DEMO_USERS
    ]


def _vendor_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": seed_id("vendor", row["code"]),
            "name": row["name"],
            "tax_id": row["tax_id"],
            "email": row["email"],
            "bank_last4": row["bank_last4"],
            "status": row["status"],
            "payment_terms_days": int(row["payment_terms_days"]),
            "early_discount_pct": Decimal(row["early_discount_pct"] or 0) or None,
            "early_discount_days": int(row["early_discount_days"] or 0) or None,
        }
        for row in _read("vendors.csv")
    ]


def _po_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": seed_id("po", row["po_number"]),
            "po_number": row["po_number"],
            "vendor_id": seed_id("vendor", row["vendor_code"]),
            "status": row["status"],
            "order_date": date.fromisoformat(row["order_date"]),
            "currency": row["currency"],
        }
        for row in _read("pos.csv")
    ]


def _po_line_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": seed_id("po_line", row["po_number"], row["line_no"]),
            "po_id": seed_id("po", row["po_number"]),
            "line_no": int(row["line_no"]),
            "sku": row["sku"],
            "description": row["description"],
            "qty_ordered": Decimal(row["qty_ordered"]),
            "unit_price": Decimal(row["unit_price"]),
            "qty_invoiced": Decimal(row["qty_invoiced"]),
        }
        for row in _read("po_lines.csv")
    ]


def _grn_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": seed_id("grn", row["grn_number"]),
            "po_id": seed_id("po", row["po_number"]),
            "grn_number": row["grn_number"],
            "received_date": date.fromisoformat(row["received_date"]),
        }
        for row in _read("grns.csv")
    ]


def _grn_line_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": seed_id("grn_line", row["grn_number"], row["line_no"]),
            "grn_id": seed_id("grn", row["grn_number"]),
            "po_line_id": seed_id("po_line", row["po_number"], row["line_no"]),
            "qty_received": Decimal(row["qty_received"]),
        }
        for row in _read("grn_lines.csv")
    ]


async def seed(session: AsyncSession) -> None:
    """Insert the demo data in the caller's transaction."""
    batches = [
        _user_rows(),
        _vendor_rows(),
        _po_rows(),
        _po_line_rows(),
        _grn_rows(),
        _grn_line_rows(),
    ]
    for model, rows in zip(SEEDED, batches, strict=True):
        await session.execute(insert(model).values(rows).on_conflict_do_nothing())


async def count_rows(session: AsyncSession) -> dict[str, int]:
    return {
        model.__tablename__: await session.scalar(select(func.count()).select_from(model)) or 0
        for model in SEEDED
    }


async def main() -> None:
    refuse_production(get_settings().database_url)
    async with get_sessionmaker()() as session:
        await seed(session)
        await session.commit()
        print(await count_rows(session))
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
