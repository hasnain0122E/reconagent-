"""Reports. Spec 07: reconciliation (R-34)."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.auth.deps import SessionDep, require_roles
from app.models import BankTransaction, Invoice, User
from app.models.enums import BankTxnStatus, InvoiceStatus, Role
from app.schemas.bank import ReconciliationReport, UnmatchedDebit, UnpaidInvoice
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
