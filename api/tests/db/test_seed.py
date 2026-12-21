from collections import Counter

from sqlalchemy import func, select

from app.models import GoodsReceipt, GRNLine, POLine, PurchaseOrder, User, Vendor
from scripts.seed import count_rows, seed


async def test_seed_is_idempotent(session):
    before = await count_rows(session)
    await seed(session)
    assert await count_rows(session) == before


async def test_seed_matches_spec(session):
    counts = await count_rows(session)
    assert counts["users"] == 4
    assert counts["vendors"] == 20
    assert counts["purchase_orders"] == 50

    assert Counter(await session.scalars(select(User.role))) == {
        "clerk": 1,
        "approver": 1,
        "manager": 1,
        "admin": 1,
    }
    assert Counter(await session.scalars(select(Vendor.status))) == {
        "active": 17,
        "inactive": 2,
        "on_hold": 1,
    }
    names = set(await session.scalars(select(Vendor.name)))
    assert {"BrightPak Ltd", "Bright Pak Limited"} <= names
    assert Counter(await session.scalars(select(PurchaseOrder.status))) == {"open": 47, "closed": 3}

    lines_per_po = select(func.count()).select_from(POLine).group_by(POLine.po_id)
    line_counts = list(await session.scalars(lines_per_po))
    assert len(line_counts) == 50
    assert min(line_counts) >= 1 and max(line_counts) <= 6


async def test_seed_deliveries_match_spec(session):
    per_po = select(func.count()).select_from(GoodsReceipt).group_by(GoodsReceipt.po_id)
    assert Counter(await session.scalars(per_po)) == {1: 38, 2: 2}

    received = (
        select(POLine.po_id)
        .join(GRNLine, GRNLine.po_line_id == POLine.id)
        .group_by(POLine.id)
        .having(func.sum(GRNLine.qty_received) < POLine.qty_ordered)
    )
    assert len(set(await session.scalars(received))) == 6  # partial deliveries
