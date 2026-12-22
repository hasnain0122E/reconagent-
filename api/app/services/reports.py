"""All report SQL (spec 08, R-36, G-13): fixed queries, bound parameters, at most 500 rows.

Every function takes the session it reads with. Routes and the Insights Agent's tools pass a
session of the SELECT-only reports engine (`db.reports_scope`); nothing here writes.
"""

import csv
import io
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, and_, case, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, AuditLog, Invoice, InvoiceException, Vendor
from app.models.enums import InvoiceStatus
from app.services.settings import get_rule_settings

ROW_LIMIT = 500
OPEN = (InvoiceStatus.PAID, InvoiceStatus.REJECTED)  # anything else is still unpaid
BUCKETS = ("0-30", "31-60", "61-90", "90+")
EXCEPTION_DAYS = 30
URGENT_LIMIT = 10
VOLUME_MONTHS = 12

Row = dict[str, Any]


def _vendor() -> Any:
    """The vendor's name from the vendor record, else as printed on the invoice."""
    return func.coalesce(Vendor.name, Invoice.vendor_name, literal("Unknown vendor"))


def _like(text: str) -> str:
    escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def month_start(today: date) -> datetime:
    return datetime(today.year, today.month, 1, tzinfo=UTC)


def _bucket(days_overdue: Any) -> Any:
    """Days past the due date. Not yet due counts as 0-30."""
    return case(
        (days_overdue <= 30, BUCKETS[0]),
        (days_overdue <= 60, BUCKETS[1]),
        (days_overdue <= 90, BUCKETS[2]),
        else_=BUCKETS[3],
    )


async def counts_by_status(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(select(Invoice.status, func.count()).group_by(Invoice.status))
    return {status: count for status, count in rows}


async def exceptions_by_reason(session: AsyncSession, since: datetime) -> dict[str, int]:
    rows = await session.execute(
        select(InvoiceException.reason_code, func.count())
        .where(InvoiceException.created_at >= since)
        .group_by(InvoiceException.reason_code)
        .order_by(func.count().desc())
    )
    return {reason: count for reason, count in rows}


async def aging_buckets(session: AsyncSession, today: date) -> list[Row]:
    overdue = literal(today, Date) - Invoice.due_date
    bucket = _bucket(overdue).label("bucket")
    rows = await session.execute(
        select(bucket, func.count(), func.coalesce(func.sum(Invoice.total), 0))
        .where(Invoice.status.not_in(OPEN), Invoice.due_date.is_not(None))
        .group_by(bucket)
    )
    found = {name: (count, amount) for name, count, amount in rows}
    return [
        {"bucket": name, "count": found.get(name, (0, 0))[0], "amount": found.get(name, (0, 0))[1]}
        for name in BUCKETS
    ]


async def average_cycle_hours(session: AsyncSession) -> Decimal | None:
    """Received -> APPROVED_FOR_PAYMENT, from the audit row of the final approval."""
    approved = (
        select(AuditLog.entity_id, func.min(AuditLog.created_at).label("at"))
        .where(
            AuditLog.entity == "invoice",
            AuditLog.action == "invoice.approved",
            AuditLog.after["status"].astext == InvoiceStatus.APPROVED_FOR_PAYMENT,
        )
        .group_by(AuditLog.entity_id)
        .subquery()
    )
    seconds = func.avg(func.extract("epoch", approved.c.at - Invoice.created_at))
    value = await session.scalar(
        select(seconds).join(
            approved, approved.c.entity_id == cast(Invoice.id, approved.c.entity_id.type)
        )
    )
    return None if value is None else (Decimal(value) / 3600).quantize(Decimal("0.1"))


async def touchless(session: AsyncSession) -> tuple[int, int]:
    """(MATCHED with no field edits, all extracted). Both counted from the audit log."""
    extracted = (
        select(AuditLog.entity_id)
        .where(AuditLog.entity == "invoice", AuditLog.action == "invoice.extracted")
        .distinct()
        .subquery()
    )
    matched = (
        select(AuditLog.entity_id)
        .where(
            AuditLog.entity == "invoice",
            AuditLog.action == "invoice.checked",
            AuditLog.after["status"].astext == InvoiceStatus.MATCHED,
        )
        .distinct()
        .subquery()
    )
    invoice_key = cast(Invoice.id, extracted.c.entity_id.type)
    total = await session.scalar(select(func.count()).select_from(extracted))
    clean = await session.scalar(
        select(func.count())
        .select_from(Invoice)
        .join(extracted, extracted.c.entity_id == invoice_key)
        .join(matched, matched.c.entity_id == invoice_key)
        .where(Invoice.last_edited_by.is_(None))
    )
    return clean or 0, total or 0


async def ai_cost_since(session: AsyncSession, since: datetime) -> Decimal:
    value = await session.scalar(
        select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(AgentRun.started_at >= since)
    )
    return Decimal(value or 0)


async def monthly_volume(session: AsyncSession, today: date) -> list[Row]:
    first = month_start(today)
    for _ in range(VOLUME_MONTHS - 1):
        first = month_start(first.date() - timedelta(days=1))
    month = func.to_char(func.date_trunc("month", Invoice.created_at), "YYYY-MM").label("month")
    rows = await session.execute(
        select(month, func.count())
        .where(Invoice.created_at >= first)
        .group_by(month)
        .order_by(month)
    )
    return [{"month": name, "count": count} for name, count in rows]


async def urgent_invoices(session: AsyncSession) -> list[Row]:
    rows = await session.execute(
        select(
            Invoice.id,
            Invoice.invoice_number,
            _vendor(),
            Invoice.total,
            Invoice.due_date,
            Invoice.status,
        )
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .where(Invoice.is_urgent.is_(True), Invoice.status.not_in(OPEN))
        .order_by(Invoice.due_date.nulls_last())
        .limit(URGENT_LIMIT)
    )
    keys = ("id", "invoice_number", "vendor", "total", "due_date", "status")
    return [dict(zip(keys, row, strict=True)) for row in rows]


async def dashboard(session: AsyncSession, today: date) -> Row:
    """R-36: the tiles and charts of /dashboard, in one call."""
    clean, extracted = await touchless(session)
    settings = await get_rule_settings(session)
    since = datetime.combine(today, datetime.min.time(), UTC) - timedelta(days=EXCEPTION_DAYS)
    return {
        "counts_by_status": await counts_by_status(session),
        "exceptions_by_reason": await exceptions_by_reason(session, since),
        "exception_days": EXCEPTION_DAYS,
        "aging": await aging_buckets(session, today),
        "avg_cycle_hours": await average_cycle_hours(session),
        "touchless_matched": clean,
        "touchless_extracted": extracted,
        "touchless_rate": (
            (Decimal(clean) / extracted).quantize(Decimal("0.001")) if extracted else None
        ),
        "ai_cost_month": await ai_cost_since(session, month_start(today)),
        "ai_budget_month": settings.monthly_ai_budget_usd,
        "monthly_volume": await monthly_volume(session, today),
        "urgent": await urgent_invoices(session),
    }


async def aging_rows(session: AsyncSession, today: date) -> list[Row]:
    overdue = (literal(today, Date) - Invoice.due_date).label("days_overdue")
    rows = await session.execute(
        select(
            Invoice.id,
            Invoice.invoice_number,
            _vendor(),
            Invoice.status,
            Invoice.total,
            Invoice.due_date,
            overdue,
            _bucket(overdue),
        )
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .where(Invoice.status.not_in(OPEN), Invoice.due_date.is_not(None))
        .order_by(overdue.desc())
        .limit(ROW_LIMIT)
    )
    keys = (
        "id",
        "invoice_number",
        "vendor",
        "status",
        "total",
        "due_date",
        "days_overdue",
        "bucket",
    )
    return [dict(zip(keys, row, strict=True)) for row in rows]


async def exception_rows(
    session: AsyncSession,
    reason: str | None = None,
    vendor: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[Row]:
    """Exceptions counted per vendor and reason, most first. Dates are when the check failed."""
    vendor_name = _vendor().label("vendor")
    query = (
        select(vendor_name, InvoiceException.reason_code, func.count().label("count"))
        .select_from(InvoiceException)
        .join(Invoice, Invoice.id == InvoiceException.invoice_id)
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
    )
    conditions = []
    if reason:
        conditions.append(InvoiceException.reason_code == reason.strip().upper())
    if vendor:
        conditions.append(vendor_name.ilike(_like(vendor)))
    if date_from:
        conditions.append(cast(InvoiceException.created_at, Date) >= date_from)
    if date_to:
        conditions.append(cast(InvoiceException.created_at, Date) <= date_to)
    rows = await session.execute(
        query.where(and_(True, *conditions))
        .group_by(vendor_name, InvoiceException.reason_code)
        .order_by(func.count().desc(), vendor_name)
        .limit(ROW_LIMIT)
    )
    return [{"vendor": v, "reason_code": r, "count": c} for v, r, c in rows]


async def invoice_rows(
    session: AsyncSession,
    status: str | None = None,
    vendor: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[Row]:
    """Invoices, newest first. Dates are invoice dates."""
    vendor_name = _vendor().label("vendor")
    conditions = []
    if status:
        conditions.append(Invoice.status == status.strip().upper())
    if vendor:
        conditions.append(vendor_name.ilike(_like(vendor)))
    if date_from:
        conditions.append(Invoice.invoice_date >= date_from)
    if date_to:
        conditions.append(Invoice.invoice_date <= date_to)
    rows = await session.execute(
        select(
            Invoice.invoice_number,
            vendor_name,
            Invoice.status,
            Invoice.total,
            Invoice.currency,
            Invoice.invoice_date,
            Invoice.due_date,
        )
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .where(and_(True, *conditions))
        .order_by(Invoice.invoice_date.desc().nulls_last(), Invoice.created_at.desc())
        .limit(ROW_LIMIT)
    )
    keys = ("invoice_number", "vendor", "status", "total", "currency", "invoice_date", "due_date")
    return [dict(zip(keys, row, strict=True)) for row in rows]


async def vendor_rows(
    session: AsyncSession, today: date, vendor: str | None = None, months: int = 3
) -> list[Row]:
    """Per vendor, invoices received in the last `months` months: counts, amount, exceptions."""
    months = max(1, min(months, 24))
    since = datetime.combine(today, datetime.min.time(), UTC) - timedelta(days=30 * months)
    exceptions = (
        select(InvoiceException.invoice_id, func.count().label("n"))
        .group_by(InvoiceException.invoice_id)
        .subquery()
    )
    vendor_name = _vendor().label("vendor")
    query = (
        select(
            vendor_name,
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.total), 0),
            func.coalesce(func.sum(exceptions.c.n), 0),
            func.count(Invoice.id).filter(Invoice.status == InvoiceStatus.PAID),
            func.count(Invoice.id).filter(Invoice.status == InvoiceStatus.DISPUTED),
        )
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .outerjoin(exceptions, exceptions.c.invoice_id == Invoice.id)
        .where(Invoice.created_at >= since)
    )
    if vendor:
        query = query.where(vendor_name.ilike(_like(vendor)))
    rows = await session.execute(
        query.group_by(vendor_name).order_by(func.count(Invoice.id).desc()).limit(ROW_LIMIT)
    )
    keys = ("vendor", "invoices", "amount", "exceptions", "paid", "disputed")
    return [dict(zip(keys, row, strict=True)) | {"months": months} for row in rows]


async def cost_rows(session: AsyncSession, month: str | None, today: date) -> list[Row]:
    """AI cost per agent and model for one month ("YYYY-MM", default this month)."""
    start = month_start(today)
    if month:
        year, number = (int(part) for part in month.split("-", 1))
        start = datetime(year, number, 1, tzinfo=UTC)
    end = month_start((start + timedelta(days=32)).date())
    rows = await session.execute(
        select(
            AgentRun.agent,
            AgentRun.model,
            func.count(),
            func.coalesce(func.sum(AgentRun.tokens_in), 0),
            func.coalesce(func.sum(AgentRun.tokens_out), 0),
            func.coalesce(func.sum(AgentRun.cost_usd), 0),
        )
        .where(AgentRun.started_at >= start, AgentRun.started_at < end)
        .group_by(AgentRun.agent, AgentRun.model)
        .order_by(func.sum(AgentRun.cost_usd).desc())
        .limit(ROW_LIMIT)
    )
    keys = ("agent", "model", "runs", "tokens_in", "tokens_out", "cost_usd")
    label = start.strftime("%Y-%m")
    return [dict(zip(keys, row, strict=True)) | {"month": label} for row in rows]


async def agent_run_rows(
    session: AsyncSession, agent: str | None = None, status: str | None = None
) -> list[Row]:
    """The latest agent runs, for /admin/runs."""
    query = select(AgentRun).order_by(AgentRun.started_at.desc()).limit(ROW_LIMIT)
    if agent:
        query = query.where(AgentRun.agent == agent)
    if status:
        query = query.where(AgentRun.status == status)
    runs = (await session.scalars(query)).all()
    return [
        {
            "id": run.id,
            "agent": run.agent,
            "model": run.model,
            "graph": run.graph,
            "status": run.status,
            "invoice_id": run.invoice_id,
            "tokens_in": run.tokens_in,
            "tokens_out": run.tokens_out,
            "cost_usd": run.cost_usd,
            "steps": run.steps,
            "trace_url": run.trace_url,
            "started_at": run.started_at,
            "ended_at": run.ended_at,
        }
        for run in runs
    ]


def to_csv(rows: Sequence[Row]) -> str:
    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return buffer.getvalue()
