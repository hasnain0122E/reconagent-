"""Reports. Spec 07: reconciliation (R-34). Spec 08: dashboard and the report tables (R-36).

Spec 08 reports read through the SELECT-only reports engine (G-13); each table also comes as
CSV with ?format=csv.
"""

from collections.abc import AsyncIterator, Sequence
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import SessionDep, require_roles
from app.db import ReportsNotConfigured, reports_scope
from app.models import BankTransaction, Invoice, User
from app.models.enums import BankTxnStatus, InvoiceStatus, Role
from app.schemas.bank import ReconciliationReport, UnmatchedDebit, UnpaidInvoice
from app.schemas.reports import (
    AgentRunRow,
    AgingRow,
    CostRow,
    Dashboard,
    ExceptionRow,
    VendorRow,
)
from app.services import reports
from app.services.reconciliation import payable_invoices
from app.services.settings import get_rule_settings

router = APIRouter(prefix="/reports", tags=["reports"])
Reader = Annotated[User, Depends(require_roles(Role.APPROVER, Role.MANAGER))]
LIST_LIMIT = 200


@router.get("/reconciliation")
async def reconciliation_report(_: Reader, session: SessionDep) -> ReconciliationReport:
    """Unmatched debits, invoices approved but unpaid after N days (R-34), counts by status."""
    days = (await get_rule_settings(session)).unpaid_alert_days
    debits = await session.scalars(
        select(BankTransaction)
        .where(BankTransaction.status == BankTxnStatus.UNMATCHED, BankTransaction.amount < 0)
        .order_by(BankTransaction.txn_date.desc())
        .limit(LIST_LIMIT)
    )
    today = datetime.now(UTC).date()
    unpaid = []
    for invoice in await payable_invoices(session):
        since = invoice.approved_on
        waiting = (today - since).days if since else 0
        if since is None or waiting > days:
            unpaid.append(
                UnpaidInvoice(
                    id=invoice.id,
                    invoice_number=invoice.invoice_number,
                    vendor=invoice.vendor_name,
                    total=invoice.total,
                    due_date=invoice.due_date,
                    status=InvoiceStatus.APPROVED_FOR_PAYMENT,
                    approved_on=since,
                    days_waiting=waiting,
                )
            )
    unpaid.sort(key=lambda item: item.days_waiting, reverse=True)
    lines = await session.execute(
        select(BankTransaction.status, func.count()).group_by(BankTransaction.status)
    )
    invoices = await session.execute(select(Invoice.status, func.count()).group_by(Invoice.status))
    return ReconciliationReport(
        unmatched_debits=[
            UnmatchedDebit(
                id=txn.id,
                statement_id=txn.statement_id,
                txn_date=txn.txn_date,
                amount=txn.amount,
                reference=txn.reference,
                counterparty=txn.counterparty,
            )
            for txn in debits
        ],
        unpaid_approved=unpaid[:LIST_LIMIT],
        unpaid_after_days=days,
        lines_by_status={status: count for status, count in lines},
        invoices_by_status={status: count for status, count in invoices},
    )


async def reports_session() -> AsyncIterator[AsyncSession]:
    """G-13: the SELECT-only connection. Without one, reports are unavailable, never writable."""
    try:
        async with reports_scope() as session:
            yield session
    except ReportsNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


ReportsSession = Annotated[AsyncSession, Depends(reports_session)]
Manager = Annotated[User, Depends(require_roles(Role.MANAGER))]
Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]
Format = Annotated[Literal["json", "csv"], Query()]
CSV = {200: {"content": {"text/csv": {}}}}


def today() -> date:
    return datetime.now(UTC).date()


def _table(rows: Sequence[dict[str, Any]], format: str, name: str) -> Any:
    if format == "csv":
        headers = {"Content-Disposition": f'attachment; filename="{name}.csv"'}
        return Response(reports.to_csv(rows), media_type="text/csv", headers=headers)
    return rows


@router.get("/dashboard")
async def dashboard(_: Manager, session: ReportsSession) -> Dashboard:
    """R-36: the tiles and charts of /dashboard."""
    return Dashboard.model_validate(await reports.dashboard(session, today()))


@router.get("/aging", responses=CSV)
async def aging(_: Manager, session: ReportsSession, format: Format = "json") -> list[AgingRow]:
    return _table(await reports.aging_rows(session, today()), format, "aging")


@router.get("/exceptions", responses=CSV)
async def exceptions(
    _: Manager,
    session: ReportsSession,
    reason: str | None = None,
    vendor: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    format: Format = "json",
) -> list[ExceptionRow]:
    rows = await reports.exception_rows(session, reason, vendor, date_from, date_to)
    return _table(rows, format, "exceptions")


@router.get("/vendors", responses=CSV)
async def vendors(
    _: Manager,
    session: ReportsSession,
    vendor: str | None = None,
    months: Annotated[int, Query(ge=1, le=24)] = 3,
    format: Format = "json",
) -> list[VendorRow]:
    rows = await reports.vendor_rows(session, today(), vendor, months)
    return _table(rows, format, "vendors")


@router.get("/ai-cost", responses=CSV)
async def ai_cost(
    _: Admin,
    session: ReportsSession,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
    format: Format = "json",
) -> list[CostRow]:
    return _table(await reports.cost_rows(session, month, today()), format, "ai-cost")


@router.get("/agent-runs")
async def agent_runs(
    _: Admin, session: ReportsSession, agent: str | None = None, status: str | None = None
) -> list[AgentRunRow]:
    """The latest agent runs for /admin/runs, newest first."""
    return await reports.agent_run_rows(session, agent, status)
