"""T-13: an invoice waiting for approval survives a restart of the API."""

import asyncio

import pytest
from sqlalchemy import select

from app.graphs import events, runtime
from app.graphs.checkpointer import open_checkpointer
from app.graphs.invoice_graph import build_graph
from app.models import Invoice
from app.models.enums import InvoiceStatus
from tests.conftest import to_text, user_id
from tests.factories import invoice_for_po

pytestmark = pytest.mark.usefixtures("background_session")
CLERK = user_id("clerk")


async def test_t13_paused_invoice_resumes_after_restart(session, database_url):
    url = to_text(database_url)
    invoice = await invoice_for_po(session, uploaded_by=CLERK)

    async with open_checkpointer(url) as checkpointer:  # first server process
        runtime.set_graph(build_graph(checkpointer))
        await runtime.restart_invoice(invoice.id, {"action": "fix", "user_id": str(CLERK)}, CLERK)
        assert (await runtime.pending_action(invoice.id))["type"] == "payment_approval"
    runtime.set_graph(None)  # the server stops; only the checkpoint in Postgres remains

    async with open_checkpointer(url) as checkpointer:  # a new process, a new graph
        runtime.set_graph(build_graph(checkpointer))
        assert (await runtime.pending_action(invoice.id))["type"] == "payment_approval"
        decision = {"action": "approve", "user_id": str(user_id("approver"))}
        await runtime.resume_invoice(invoice.id, decision)
        assert await runtime.pending_action(invoice.id) is None

    status = await session.scalar(select(Invoice.status).where(Invoice.id == invoice.id))
    assert status == InvoiceStatus.APPROVED_FOR_PAYMENT


async def test_live_events_end_when_the_invoice_waits(session, client, auth):
    invoice = await invoice_for_po(session, uploaded_by=CLERK)
    await session.commit()  # the stream ends its own transaction; keep the invoice
    invoice_id = invoice.id  # the stream's rollback expires loaded objects

    async def run_later() -> None:
        # Start once the client listens. Polling is fine here: no event exists for it.
        while invoice_id not in events._subscribers:  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        await runtime.restart_invoice(invoice_id, {"action": "fix", "user_id": str(CLERK)}, CLERK)

    task = asyncio.create_task(run_later())
    response = await client.get(f"/invoices/{invoice_id}/events", headers=auth("clerk"))
    await task
    lines = [line for line in response.text.splitlines() if line.startswith("data: ")]
    assert lines[0] == 'data: {"step": "status", "status": "EXTRACTED", "message": ""}'
    assert '"step": "run_checks", "status": "running"' in lines[2]
    assert (
        lines[-1] == 'data: {"step": "await_payment_approval", "status": "waiting", "message": ""}'
    )
    assert response.headers["content-type"].startswith("text/event-stream")
    assert not events._subscribers  # the stream cleaned up after itself


async def test_run_stopped_between_steps_is_continued_after_restart(session, monkeypatch):
    """The server stops while a run is between steps; on startup recover() continues it."""
    invoice = await invoice_for_po(session, uploaded_by=CLERK)
    graph = runtime.get_graph()
    decision = {"action": "fix", "user_id": str(CLERK)}
    payload = {"invoice_id": str(invoice.id), "user_id": str(CLERK), "restart": True}
    # Run only the first step, as if the process died right after it.
    await graph.ainvoke(
        payload | {"human_decision": decision},
        runtime.config(invoice.id),
        interrupt_after=["reopen"],
    )
    assert (await graph.aget_state(runtime.config(invoice.id))).next == ("run_checks",)

    assert await runtime.recover() == 1
    assert (await runtime.pending_action(invoice.id))["type"] == "payment_approval"
    assert await runtime.recover() == 0  # a paused invoice is left alone


async def test_live_events_end_at_once_for_a_settled_invoice(session, client, auth):
    invoice = await invoice_for_po(session, uploaded_by=CLERK, status=InvoiceStatus.NEEDS_MANUAL)
    response = await client.get(f"/invoices/{invoice.id}/events", headers=auth("clerk"))
    lines = [line for line in response.text.splitlines() if line.startswith("data: ")]
    assert lines == [
        'data: {"step": "status", "status": "NEEDS_MANUAL", "message": ""}',
        'data: {"step": "status", "status": "done", "message": "NEEDS_MANUAL"}',
    ]
    assert not events._subscribers
