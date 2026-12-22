"""Read-only report tools of the Insights Agent (R-37, G-13). Thin wrappers over services/reports.

Queries run on the SELECT-only reports session; the role check and audit row (G-10) use the
app's own session, because the reports role cannot write. The model never writes SQL.
"""

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any

from langchain_core.tools import BaseTool, tool
from pydantic import Field
from pydantic_core import to_jsonable_python
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import InvoiceStatus, Role
from app.schemas.matching import ReasonCode
from app.services import reports
from app.tools.context import ToolContext

AGENT = "insights"
READERS = (Role.MANAGER,)  # "all reports, chat" (roles table)
ROWS_FOR_MODEL = 50  # the model sees at most this many rows; the UI table can show more


@dataclass
class ReportRun:
    """One chat run: the reports session, what was called, and a hook for live progress."""

    reports: AsyncSession
    today: date
    calls: list[dict[str, Any]] = field(default_factory=list)  # the sources the UI shows (R-38)
    last_rows: list[dict[str, Any]] = field(default_factory=list)
    on_call: Callable[[dict[str, Any]], None] | None = None


StatusArg = Annotated[
    InvoiceStatus | None,
    Field(
        description="PENDING_APPROVAL = waiting for approval; APPROVED_FOR_PAYMENT = approved, "
        "not yet paid; EXCEPTION = failed a check; NEEDS_MANUAL = the AI could not read it; "
        "DISPUTED = vendor asked to correct it; ON_HOLD = vendor blocked"
    ),
]
ReasonArg = Annotated[ReasonCode | None, Field(description="Which check failed")]


def _args(**values: Any) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value not in (None, "")}


async def _run(
    context: ToolContext, run: ReportRun, name: str, args: dict[str, Any], rows: list[dict]
) -> dict[str, Any]:
    rows = to_jsonable_python(rows)
    result = {"rows": rows[:ROWS_FOR_MODEL], "total_rows": len(rows)}
    context.results.append({"tool": name, "result": result})  # grounding sources (G-06)
    run.calls.append({"tool": name, "args": to_jsonable_python(args), "rows": len(rows)})
    run.last_rows = rows
    return result


async def _start(context: ToolContext, run: ReportRun, name: str, args: dict[str, Any]) -> None:
    await context.authorize(name, args, *READERS)
    if run.on_call:
        run.on_call({"type": "tool", "tool": name, "args": to_jsonable_python(args)})


def report_tools(context: ToolContext, run: ReportRun) -> list[BaseTool]:
    """The five tools of the Insights Agent. Every argument is a bound parameter."""
    lock = asyncio.Lock()  # one session, one query at a time

    @tool("query_invoices")
    async def query_invoices(
        status: StatusArg = None,
        vendor: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """Invoices, newest first, filtered by status, part of the vendor name, and invoice date
        range (YYYY-MM-DD). total_rows is how many invoices were found.

        Statuses: RECEIVED and EXTRACTED (just arrived), MATCHED (passed the checks),
        EXCEPTION (failed a check), NEEDS_MANUAL (AI could not read it), UNKNOWN_VENDOR,
        PENDING_APPROVAL (waiting for approval), APPROVED_FOR_PAYMENT (approved, not yet paid),
        PAID, DISPUTED (vendor asked to correct it), REJECTED, ON_HOLD (vendor blocked)."""
        args = _args(status=status, vendor=vendor, date_from=date_from, date_to=date_to)
        async with lock:
            await _start(context, run, "query_invoices", args)
            rows = await reports.invoice_rows(run.reports, status, vendor, date_from, date_to)
            return await _run(context, run, "query_invoices", args, rows)

    @tool("query_exceptions")
    async def query_exceptions(
        reason: ReasonArg = None,
        vendor: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """Failed checks counted per vendor and reason code, most first. Dates (YYYY-MM-DD) are
        when the check failed. Reason codes: PRICE_VARIANCE, QTY_EXCEEDS_RECEIPT, TOTAL_VARIANCE,
        UNORDERED_ITEM, PO_EXHAUSTED, MISSING_PO, PO_NOT_FOUND, DUPLICATE, NEAR_DUPLICATE,
        ARITHMETIC_MISMATCH, UNKNOWN_VENDOR, VENDOR_BLOCKED, LOW_CONFIDENCE."""
        args = _args(reason=reason, vendor=vendor, date_from=date_from, date_to=date_to)
        async with lock:
            await _start(context, run, "query_exceptions", args)
            rows = await reports.exception_rows(run.reports, reason, vendor, date_from, date_to)
            return await _run(context, run, "query_exceptions", args, rows)

    @tool("aging_report")
    async def aging_report() -> dict[str, Any]:
        """Unpaid invoices by days past their due date, in buckets 0-30, 31-60, 61-90, 90+."""
        async with lock:
            await _start(context, run, "aging_report", {})
            rows = await reports.aging_buckets(run.reports, run.today)
            return await _run(context, run, "aging_report", {}, rows)

    @tool("vendor_stats")
    async def vendor_stats(vendor: str | None = None, months: int = 3) -> dict[str, Any]:
        """Per vendor, for invoices received in the last `months` months: number of invoices,
        amount, exceptions, paid and disputed."""
        args = _args(vendor=vendor, months=months)
        async with lock:
            await _start(context, run, "vendor_stats", args)
            rows = await reports.vendor_rows(run.reports, run.today, vendor, months)
            return await _run(context, run, "vendor_stats", args, rows)

    @tool("cost_report")
    async def cost_report(month: str | None = None) -> dict[str, Any]:
        """AI cost per agent and model for a month written YYYY-MM (default: this month)."""
        args = _args(month=month)
        async with lock:
            await _start(context, run, "cost_report", args)
            try:
                rows = await reports.cost_rows(run.reports, month, run.today)
            except ValueError:
                return {"error": "month must be written YYYY-MM"}
            return await _run(context, run, "cost_report", args, rows)

    return [query_invoices, query_exceptions, aging_report, vendor_stats, cost_report]


def tool_context(session: AsyncSession, user_id: uuid.UUID, role: Role) -> ToolContext:
    return ToolContext(session, user_id, role, AGENT)
