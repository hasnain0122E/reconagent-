"""The invoice graph through the API, with fake models (spec 05)."""

import uuid
from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import func, select

from app.graphs import invoice_graph, runtime
from app.models import (
    AgentRun,
    AuditLog,
    EmailDraftRow,
    Invoice,
    InvoiceException,
    POLine,
    PurchaseOrder,
)
from app.models.enums import EmailStatus, InvoiceStatus
from app.services import emails, mailer
from app.services.emails import EmailRefused
from app.services.matching_service import Actor
from tests.conftest import user_id
from tests.factories import invoice_for_po
from tests.fake_llm import USAGE

pytestmark = pytest.mark.usefixtures("background_session")
CLERK = user_id("clerk")


def call(name: str, **args) -> AIMessage:
    """A model answer that calls one tool."""
    tool_call = {"name": name, "args": args, "id": f"call-{uuid.uuid4().hex[:8]}"}
    return AIMessage("", tool_calls=[tool_call], usage_metadata=USAGE)


def analysis(*items: tuple[str, str, str]) -> AIMessage:
    rows = [{"reason_code": c, "explanation": e, "suggested_action": a} for c, e, a in items]
    return call("ExceptionAnalysis", items=rows)


async def po_price(session, po_number: str = "PO-1002", line_no: int = 1) -> Decimal:
    query = (
        select(POLine.unit_price)
        .join(PurchaseOrder)
        .where(PurchaseOrder.po_number == po_number, POLine.line_no == line_no)
    )
    return await session.scalar(query)


async def checked(session, po_number: str = "PO-1002", **changes) -> Invoice:
    """An extracted invoice, sent through the graph from the checks on."""
    invoice = await invoice_for_po(session, po_number, **{"uploaded_by": CLERK} | changes)
    await runtime.restart_invoice(invoice.id, {"action": "fix", "user_id": str(CLERK)}, CLERK)
    await session.refresh(invoice)
    return invoice


async def pending(invoice: Invoice) -> str | None:
    action = await runtime.pending_action(invoice.id)
    return action["type"] if action else None


@pytest.fixture
def decide(client, auth):
    async def send(invoice: Invoice, role: str, action: str, **body):
        url = f"/invoices/{invoice.id}/decision"
        return await client.post(url, json={"action": action, **body}, headers=auth(role))

    return send


async def variance_invoice(session, fake_llm, *extra_answers):
    """PO-1002 billed 10% over the agreed prices, explained by the analyst."""
    price = await po_price(session)
    billed = (price * Decimal("1.10")).quantize(Decimal("0.01"))
    text = f"The invoice charges {billed} per unit; purchase order PO-1002 agreed {price}."
    model = fake_llm(
        call("get_po", po_number="PO-1002"),
        analysis(("PRICE_VARIANCE", text, "dispute"), ("TOTAL_VARIANCE", text, "dispute")),
        *extra_answers,
    )
    invoice = await checked(session, price_factor="1.10")
    return invoice, model, price, billed


async def test_r20_clean_invoice_waits_for_approval_then_is_approved(session, decide):
    invoice = await checked(session)
    assert (invoice.status, await pending(invoice)) == ("PENDING_APPROVAL", "payment_approval")
    assert (await decide(invoice, "approver", "approve")).status_code == 202
    await session.refresh(invoice)
    assert invoice.status == InvoiceStatus.APPROVED_FOR_PAYMENT
    assert await pending(invoice) is None


async def test_r21_exception_gets_grounded_explanation(session, fake_llm, client, auth):
    invoice, model, price, billed = await variance_invoice(session, fake_llm)
    assert (invoice.status, await pending(invoice)) == ("EXCEPTION", "exception_decision")
    rows = (
        await session.scalars(select(InvoiceException).order_by(InvoiceException.reason_code))
    ).all()
    assert [row.reason_code for row in rows] == ["PRICE_VARIANCE", "TOTAL_VARIANCE"]
    assert str(billed) in rows[0].ai_summary
    assert {"value": str(price), "source": "facts"} in rows[0].cited_numbers
    assert rows[0].suggested_action == "dispute"
    # The analyst saw the fact sheet as data, and its tool call was audited (G-10).
    assert "<invoice_data>" in str(model.received[0])
    tool_rows = await session.scalars(select(AuditLog).where(AuditLog.action == "tool.call"))
    assert [row.entity_id for row in tool_rows] == ["get_po"]
    body = (await client.get(f"/invoices/{invoice.id}", headers=auth("clerk"))).json()
    assert body["pending_action"]["type"] == "exception_decision"
    assert len(body["exceptions"]) == 2
    open_rows = (await client.get("/exceptions", headers=auth("clerk"))).json()
    assert len(open_rows) == 2


async def test_g14_several_tools_in_one_answer_share_the_session(session, fake_llm):
    """The agent runs tool calls of one answer in parallel; they must not collide."""
    three = AIMessage(
        "",
        tool_calls=[
            {"name": "get_po", "args": {"po_number": "PO-1002"}, "id": "a"},
            {"name": "get_grn", "args": {"po_number": "PO-1002"}, "id": "b"},
            {"name": "get_vendor_history", "args": {}, "id": "c"},
        ],
        usage_metadata=USAGE,
    )
    fake_llm(three, analysis(("PRICE_VARIANCE", "See the purchase order.", "dispute")))
    invoice = await checked(session, price_factor="1.10")
    assert await pending(invoice) == "exception_decision"
    tools = await session.scalars(select(AuditLog.entity_id).where(AuditLog.action == "tool.call"))
    assert sorted(tools) == ["get_grn", "get_po", "get_vendor_history"]


async def test_g06_ungrounded_explanation_is_regenerated_then_dropped(session, fake_llm):
    made_up = analysis(("PRICE_VARIANCE", "The price is 123.45% too high.", "dispute"))
    fake_llm(made_up, made_up)
    invoice = await checked(session, price_factor="1.10")
    rows = (await session.scalars(select(InvoiceException))).all()
    assert rows and all(row.ai_summary is None for row in rows)
    assert await pending(invoice) == "exception_decision"


async def test_g17_same_tool_call_twice_stops_the_agent(session, fake_llm):
    fake_llm(call("get_po", po_number="PO-1002"), call("get_po", po_number="PO-1002"))
    invoice = await checked(session, price_factor="1.10")
    assert all(row.ai_summary is None for row in await session.scalars(select(InvoiceException)))
    assert await session.scalar(select(func.count()).where(AuditLog.action == "agent.loop_stopped"))
    assert await pending(invoice) == "exception_decision"


async def test_dispute_email_is_drafted_approved_and_sent_once(
    session, fake_llm, decide, client, auth, sent_mail
):
    subject, body = "Invoice INV-PO-1002", "Dear team,\nPlease send a credit note.\nKind regards"
    invoice, *_ = await variance_invoice(session, fake_llm, {"subject": subject, "body": body})
    assert (await decide(invoice, "clerk", "dispute")).status_code == 202
    assert await pending(invoice) == "email_approval"
    draft = (await session.scalars(select(EmailDraftRow))).one()
    assert (draft.status, draft.to_email, draft.subject) == (
        "draft",
        "billing@brightpaklimited.example.com",
        subject,
    )

    url = f"/emails/{draft.id}/approve-send"
    assert (await client.post(url, headers=auth("clerk"))).status_code == 403  # R-25
    assert sent_mail == []
    assert (await client.post(url, headers=auth("approver"))).status_code == 202
    await session.refresh(invoice)
    await session.refresh(draft)
    assert (invoice.status, draft.status) == ("DISPUTED", "sent")
    assert [mail["to"] for mail in sent_mail] == [draft.to_email]
    # G-12: a retried send step sends nothing more; the graph is no longer waiting.
    assert not await emails.send_dispute_email(session, draft.id, Actor("user", CLERK))
    assert (await client.post(url, headers=auth("approver"))).status_code == 409
    assert len(sent_mail) == 1


async def test_r25_unapproved_draft_is_never_sent(session, sent_mail):
    invoice = await invoice_for_po(session)
    draft = EmailDraftRow(invoice_id=invoice.id, to_email="x@y.example", subject="s", body="b")
    session.add(draft)
    await session.flush()
    with pytest.raises(EmailRefused, match="not been approved"):
        await emails.send_dispute_email(session, draft.id, Actor("user", CLERK))
    assert sent_mail == []


async def test_g07_draft_breaking_rules_is_blocked_until_a_person_fixes_it(
    session, fake_llm, decide, client, auth, sent_mail
):
    bad = {"subject": "Invoice", "body": "We will pay you on Friday."}
    invoice, *_ = await variance_invoice(session, fake_llm, bad, bad)
    await decide(invoice, "clerk", "dispute")
    draft = (await session.scalars(select(EmailDraftRow))).one()
    assert draft.status == EmailStatus.BLOCKED
    url = f"/emails/{draft.id}"
    assert (await client.post(f"{url}/approve-send", headers=auth("approver"))).status_code == 409
    rewrite = {"subject": "Invoice INV-PO-1002", "body": "Please send a credit note."}
    threat = rewrite | {"body": "Send a credit note or we go to court."}
    assert (await client.put(url, json=threat, headers=auth("clerk"))).status_code == 422
    assert (await client.put(url, json=rewrite, headers=auth("clerk"))).status_code == 200
    assert (await client.post(f"{url}/approve-send", headers=auth("approver"))).status_code == 202
    assert len(sent_mail) == 1


async def test_email_discard_returns_to_the_decision(session, fake_llm, decide):
    invoice, *_ = await variance_invoice(
        session, fake_llm, {"subject": "Invoice", "body": "Please check."}
    )
    await decide(invoice, "clerk", "dispute")
    assert (await decide(invoice, "clerk", "discard")).status_code == 202
    assert await pending(invoice) == "exception_decision"
    assert (await session.scalars(select(EmailDraftRow))).one().status == "discarded"


async def test_sending_failure_keeps_the_email_waiting(
    session, fake_llm, decide, monkeypatch, sent_mail
):
    invoice, *_ = await variance_invoice(
        session, fake_llm, {"subject": "Invoice", "body": "Please check."}
    )
    await decide(invoice, "clerk", "dispute")
    working = mailer.send

    async def down(*args, **kwargs):
        raise OSError("SMTP down")

    monkeypatch.setattr(mailer, "send", down)
    await decide(invoice, "approver", "send")
    assert await pending(invoice) == "email_approval"
    monkeypatch.setattr(mailer, "send", working)
    await decide(invoice, "approver", "send")
    await session.refresh(invoice)
    assert (invoice.status, len(sent_mail)) == ("DISPUTED", 1)


async def test_r27_no_fourth_dispute_email(session, fake_llm, decide):
    invoice, *_ = await variance_invoice(session, fake_llm)
    for _ in range(3):
        session.add(
            EmailDraftRow(
                invoice_id=invoice.id, to_email="a@b.example", subject="s", body="b", status="sent"
            )
        )
    response = await decide(invoice, "clerk", "dispute")
    assert response.status_code == 403
    assert "manager" in response.json()["detail"]


async def test_r22_manager_accepts_with_reason_then_it_is_approved(session, fake_llm, decide):
    invoice, *_ = await variance_invoice(session, fake_llm)
    assert (await decide(invoice, "approver", "accept", reason="fine")).status_code == 403
    assert (await decide(invoice, "manager", "accept")).status_code == 403  # no reason
    assert (
        await decide(invoice, "manager", "accept", reason="Price rise agreed by phone")
    ).status_code == 202
    await session.refresh(invoice)
    assert (invoice.status, invoice.accepted_by) == ("PENDING_APPROVAL", user_id("manager"))
    assert await pending(invoice) == "payment_approval"
    rows = await session.scalars(select(InvoiceException))
    assert {row.resolution for row in rows} == {"accepted"}


async def test_reject_exception(session, fake_llm, decide):
    invoice, *_ = await variance_invoice(session, fake_llm)
    assert (await decide(invoice, "clerk", "reject")).status_code == 403
    assert (await decide(invoice, "approver", "reject", comment="Wrong vendor")).status_code == 202
    await session.refresh(invoice)
    assert invoice.status == InvoiceStatus.REJECTED


async def test_fix_fields_reruns_checks(session, fake_llm, client, auth, decide):
    invoice, *_ = await variance_invoice(session, fake_llm)
    po_lines = (
        await session.scalars(
            select(POLine)
            .join(PurchaseOrder)
            .where(PurchaseOrder.po_number == "PO-1002")
            .order_by(POLine.line_no)
        )
    ).all()
    lines = [
        {
            "description": po_line.description,
            "qty": str(po_line.qty_ordered),
            "unit_price": str(po_line.unit_price),
            "line_total": str(po_line.qty_ordered * po_line.unit_price),
        }
        for po_line in po_lines
    ]
    total = str(sum(po_line.qty_ordered * po_line.unit_price for po_line in po_lines))
    body = {"lines": lines, "subtotal": total, "total": total}
    response = await client.patch(
        f"/invoices/{invoice.id}/fields", json=body, headers=auth("clerk")
    )
    assert response.status_code == 202
    await session.refresh(invoice)
    assert (invoice.status, invoice.last_edited_by) == ("PENDING_APPROVAL", CLERK)
    assert invoice.field_confidence["lines"] == 1.0
    assert {row.resolution for row in await session.scalars(select(InvoiceException))} == {"fixed"}
    # SD-1: an approver who edited the invoice cannot approve it either.
    edit = await client.patch(f"/invoices/{invoice.id}/fields", json={}, headers=auth("approver"))
    assert edit.status_code == 409  # waiting for approval: no edits


async def test_unknown_vendor_is_fixed_and_checked_again(session, client, auth):
    invoice = await checked(session, vendor_name="Brite Pack", vendor_tax_id=None)
    assert (invoice.status, await pending(invoice)) == ("UNKNOWN_VENDOR", None)
    body = {"vendor_name": "Bright Pak Limited"}
    assert (
        await client.patch(f"/invoices/{invoice.id}/fields", json=body, headers=auth("clerk"))
    ).status_code == 202
    await session.refresh(invoice)
    assert invoice.status == InvoiceStatus.PENDING_APPROVAL


async def test_sd1_and_r29_approval_limits(session, decide):
    mine = await checked(session, "PO-1005")  # uploaded by the clerk
    assert mine.status == InvoiceStatus.PENDING_APPROVAL
    assert (await decide(mine, "clerk", "approve")).status_code == 403
    own = await checked(session, uploaded_by=user_id("approver"))
    assert (await decide(own, "clerk", "approve")).status_code == 403
    response = await decide(own, "approver", "approve")
    assert (response.status_code, response.json()["detail"]) == (403, "You uploaded this invoice")
    over = await checked(session, "PO-1037")  # $7,403.70
    assert over.status == InvoiceStatus.PENDING_APPROVAL
    response = await decide(over, "approver", "approve")
    assert (response.status_code, response.json()["detail"]) == (403, "Over your $5,000 limit")
    assert (await decide(over, "manager", "approve")).status_code == 202


async def test_sd2_over_20000_needs_approver_then_manager(session, decide):
    invoice = await checked(session, "PO-1031")  # $45,245.80
    assert (await decide(invoice, "manager", "approve")).status_code == 403
    assert (await decide(invoice, "approver", "approve")).status_code == 202
    await session.refresh(invoice)
    assert (invoice.status, await pending(invoice)) == ("PENDING_APPROVAL", "payment_approval")
    assert (await decide(invoice, "approver", "approve")).status_code == 403  # not twice
    assert (await decide(invoice, "manager", "approve")).status_code == 202
    await session.refresh(invoice)
    assert invoice.status == InvoiceStatus.APPROVED_FOR_PAYMENT


async def test_payment_rejected(session, decide):
    invoice = await checked(session)
    assert (await decide(invoice, "approver", "reject", comment="Not ours")).status_code == 202
    await session.refresh(invoice)
    assert invoice.status == InvoiceStatus.REJECTED


async def test_decision_not_waited_for_is_a_conflict(session, decide):
    invoice = await checked(session)
    assert (await decide(invoice, "manager", "dispute")).status_code == 409


async def test_r12_duplicate_stops_without_ai(session, fake_llm):
    model = fake_llm()
    await checked(session)
    copy = await checked(session)
    assert (copy.status, await pending(copy)) == ("EXCEPTION", None)
    assert model.received == []


async def test_g14_step_cap(session, monkeypatch):
    monkeypatch.setattr(invoice_graph, "MAX_STEPS", 1)
    invoice = await checked(session)
    reason = await session.scalar(
        select(AuditLog.after).where(AuditLog.action == "invoice.needs_manual")
    )
    assert (invoice.status, reason["reason"]) == ("NEEDS_MANUAL", "STEP_LIMIT")


async def test_g15_budget_stop_during_analysis(session, fake_llm):
    session.add(AgentRun(agent="x", model="x", status="ok", cost_usd=20))
    model = fake_llm()
    invoice = await checked(session, price_factor="1.10")
    reason = await session.scalar(
        select(AuditLog.after).where(AuditLog.action == "invoice.needs_manual")
    )
    assert (invoice.status, reason["reason"]) == ("NEEDS_MANUAL", "BUDGET_EXCEEDED")
    assert model.received == []


async def test_invoice_list_and_payment_export(session, decide, client, auth):
    invoice = await checked(session)
    await decide(invoice, "approver", "approve")
    page = (await client.get("/invoices?status=APPROVED_FOR_PAYMENT", headers=auth("clerk"))).json()
    assert [row["id"] for row in page["items"]] == [str(invoice.id)]
    assert page["items"][0]["vendor_name"] == "Bright Pak Limited"
    assert (await client.get("/payments/export", headers=auth("approver"))).status_code == 403
    csv = (await client.get("/payments/export", headers=auth("manager"))).text.splitlines()
    assert csv[0].startswith("invoice_id,vendor")
    assert csv[1].startswith(f"{invoice.id},Bright Pak Limited")
