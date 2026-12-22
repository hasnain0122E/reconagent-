"""Bank statement import and match decisions (spec 07). Approvers and managers only."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from sqlalchemy import func, select

from app.auth.deps import SessionDep, require_roles
from app.graphs import reconcile_runtime
from app.models import BankStatement, BankTransaction, Invoice, User, Vendor
from app.schemas.bank import (
    BankLineOut,
    ConfirmIn,
    InvoiceBrief,
    MatchOption,
    RejectIn,
    StatementDetail,
    StatementOut,
)
from app.services import reconciliation
from app.services.bank_import import MAX_BYTES, StatementInvalid, parse_statement, save_statement
from app.services.reconciliation import CONFIRMERS, BankDecision, MatchRefused

router = APIRouter(prefix="/bank", tags=["bank"])
Confirmer = Annotated[User, Depends(require_roles(*CONFIRMERS))]
LIST_LIMIT = 20


async def _counts(session: SessionDep, statement_ids: list[uuid.UUID]) -> dict:
    rows = await session.execute(
        select(BankTransaction.statement_id, BankTransaction.status, func.count())
        .where(BankTransaction.statement_id.in_(statement_ids))
        .group_by(BankTransaction.statement_id, BankTransaction.status)
    )
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for statement_id, line_status, count in rows:
        counts.setdefault(statement_id, {})[line_status] = count
    return counts


async def _summary(session: SessionDep, statement: BankStatement, counts: dict) -> StatementOut:
    return StatementOut(
        id=statement.id,
        filename=statement.filename,
        row_count=statement.row_count,
        created_at=statement.created_at,
        counts=counts.get(statement.id, {}),
        processing=await reconcile_runtime.is_running(statement.id),
    )


@router.post("/statements", status_code=status.HTTP_202_ACCEPTED)
async def import_statement(
    file: UploadFile, user: Confirmer, session: SessionDep, background: BackgroundTasks
) -> StatementOut:
    """R-32: store the lines and start matching in the background."""
    try:
        lines = parse_statement(await file.read(MAX_BYTES + 1))
    except StatementInvalid as exc:
        detail = {"code": "invalid_csv", "message": str(exc), "errors": exc.errors}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc
    statement = await save_statement(session, file.filename or "statement.csv", lines, user.id)
    await session.commit()
    reconcile_runtime.schedule_start(background, statement.id, user.id)
    counts = {statement.id: {"unmatched": len(lines)}}
    return await _summary(session, statement, counts)


@router.get("/statements")
async def list_statements(_: Confirmer, session: SessionDep) -> list[StatementOut]:
    statements = (
        await session.scalars(
            select(BankStatement).order_by(BankStatement.created_at.desc()).limit(LIST_LIMIT)
        )
    ).all()
    counts = await _counts(session, [s.id for s in statements])
    return [await _summary(session, statement, counts) for statement in statements]


async def _briefs(session: SessionDep, ids: set[uuid.UUID]) -> dict[uuid.UUID, InvoiceBrief]:
    if not ids:
        return {}
    rows = await session.execute(
        select(Invoice, Vendor.name)
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .where(Invoice.id.in_(ids))
    )
    return {
        invoice.id: InvoiceBrief(
            id=invoice.id,
            invoice_number=invoice.invoice_number,
            vendor=vendor_name or invoice.vendor_name,
            total=invoice.total,
            due_date=invoice.due_date,
            status=invoice.status,
        )
        for invoice, vendor_name in rows
    }


def _line(txn: BankTransaction, briefs: dict[uuid.UUID, InvoiceBrief]) -> BankLineOut:
    suggestion = txn.suggestion or {}
    options = []
    for option in suggestion.get("options", []):
        ids = [uuid.UUID(i) for i in option["invoice_ids"]]
        invoices = [briefs[i] for i in ids if i in briefs]
        options.append(
            MatchOption(
                invoice_ids=ids,
                kind=option["kind"],
                reason=option["reason"],
                invoices=invoices,
                total=sum((i.total or 0 for i in invoices), start=0),
            )
        )
    return BankLineOut(
        id=txn.id,
        txn_date=txn.txn_date,
        amount=txn.amount,
        reference=txn.reference,
        counterparty=txn.counterparty,
        status=txn.status,
        source=suggestion.get("source"),
        options=options,
        matched=[briefs[i] for i in txn.matched_invoice_ids if i in briefs],
        rejected=bool(suggestion.get("rejected")),
    )


@router.get("/statements/{statement_id}")
async def get_statement(
    statement_id: uuid.UUID, _: Confirmer, session: SessionDep
) -> StatementDetail:
    statement = await session.get(BankStatement, statement_id)
    if statement is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bank statement not found")
    txns = (
        await session.scalars(
            select(BankTransaction)
            .where(BankTransaction.statement_id == statement_id)
            .order_by(BankTransaction.txn_date, BankTransaction.id)
        )
    ).all()
    ids = {i for txn in txns for i in txn.matched_invoice_ids}
    ids |= {i for txn in txns for option in reconciliation.options_of(txn) for i in option}
    briefs = await _briefs(session, ids)
    summary = await _summary(session, statement, await _counts(session, [statement_id]))
    try:
        waiting = await reconcile_runtime.is_waiting(statement_id)
    except reconcile_runtime.GraphNotReady:
        waiting = False
    return StatementDetail(
        **summary.model_dump(), waiting=waiting, lines=[_line(txn, briefs) for txn in txns]
    )


async def _decide(session: SessionDep, txn_id: uuid.UUID, decision: BankDecision) -> BankLineOut:
    """Check now for a clear answer, then resume the graph, which checks again (G-11)."""
    txn = await session.get(BankTransaction, txn_id)
    if txn is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bank line not found")
    statement_id = txn.statement_id
    try:
        await reconciliation.check_decision(session, statement_id, decision)
    except MatchRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    try:
        waiting = await reconcile_runtime.is_waiting(statement_id)
    except reconcile_runtime.GraphNotReady:
        waiting = False
    if not waiting or await reconcile_runtime.is_running(statement_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Still matching this statement; try again")
    await session.rollback()  # the graph step uses its own session; read its result afresh
    await reconcile_runtime.resume(statement_id, decision.value())
    txn = await session.get_one(BankTransaction, txn_id, populate_existing=True)
    if txn.status == "suggested":  # the graph refused it: something changed in between
        raise HTTPException(status.HTTP_409_CONFLICT, "The match could not be saved; reload")
    ids = set(txn.matched_invoice_ids) | {i for o in reconciliation.options_of(txn) for i in o}
    return _line(txn, await _briefs(session, ids))


@router.post("/matches/{txn_id}/confirm")
async def confirm_match(
    txn_id: uuid.UUID, body: ConfirmIn, user: Confirmer, session: SessionDep
) -> BankLineOut:
    """R-35: a person confirms; the invoices become PAID."""
    txn = await session.get(BankTransaction, txn_id)
    if txn is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bank line not found")
    options = reconciliation.options_of(txn)
    if body.invoice_ids is None:
        if len(options) != 1:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose which suggested match to confirm"
            )
        chosen = options[0]
    else:
        chosen = tuple(body.invoice_ids)
    decision = BankDecision(txn_id, "confirm", user.id, chosen)
    return await _decide(session, txn_id, decision)


@router.post("/matches/{txn_id}/reject")
async def reject_match(
    txn_id: uuid.UUID, body: RejectIn, user: Confirmer, session: SessionDep
) -> BankLineOut:
    decision = BankDecision(txn_id, "reject", user.id, reason=body.reason)
    return await _decide(session, txn_id, decision)
