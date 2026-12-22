"""Bank reconciliation through the API (spec 07): code matches, AI suggests, a person confirms."""

import uuid
from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.agents.llm import AIUnavailable
from app.graphs import reconcile_runtime
from app.models import AgentRun, AuditLog, Invoice
from app.models.enums import InvoiceStatus
from app.services.matching_service import SYSTEM, transition_status
from scripts.seed import SEED_DIR
from scripts.seed_demo_invoices import create_demo_invoices, invoice_id
from tests.conftest import user_id
from tests.fake_llm import USAGE

pytestmark = pytest.mark.usefixtures("background_session")
SAMPLE = (SEED_DIR / "bank_sample.csv").read_bytes()
APPROVER = user_id("approver")


def call(name: str, **args) -> AIMessage:
    tool_call = {"name": name, "args": args, "id": f"call-{uuid.uuid4().hex[:8]}"}
    return AIMessage("", tool_calls=[tool_call], usage_metadata=USAGE)


@pytest.fixture
async def demo(session):
    await create_demo_invoices(session)
    await session.commit()


async def upload(client, auth, data: bytes, role: str = "approver"):
    files = {"file": ("statement.csv", data, "text/csv")}
    return await client.post("/bank/statements", files=files, headers=auth(role))


async def statement(client, auth, statement_id: str) -> dict:
    response = await client.get(f"/bank/statements/{statement_id}", headers=auth("approver"))
    assert response.status_code == 200, response.text
    return response.json()


def by_amount(detail: dict) -> dict[str, dict]:
    return {line["amount"]: line for line in detail["lines"]}


def numbers(option: dict) -> list[str]:
    return sorted(invoice["invoice_number"] for invoice in option["invoices"])


async def status_of(session, number: str) -> str:
    return await session.scalar(
        select(Invoice.status)
        .where(Invoice.id == invoice_id(number))
        .execution_options(populate_existing=True)
    )


async def imported(client, auth) -> tuple[str, dict[str, dict]]:
    response = await upload(client, auth, SAMPLE)
    assert response.status_code == 202, response.text
    statement_id = response.json()["id"]
    return statement_id, by_amount(await statement(client, auth, statement_id))


@pytest.mark.usefixtures("demo")
async def test_r32_r33_sample_csv_gives_each_expected_result(client, auth, session, fake_llm):
    model = fake_llm()  # any model call would fail: none is needed for the sample
    statement_id, lines = await imported(client, auth)

    exact = lines["-1250.37"]
    assert exact["status"] == "matched" and exact["source"] == "code"
    assert [i["invoice_number"] for i in exact["matched"]] == ["BNK-1001"]
    assert await status_of(session, "BNK-1001") == InvoiceStatus.PAID

    window = lines["-845.60"]
    assert window["status"] == "suggested" and window["options"][0]["kind"] == "date_window"
    combined = lines["-1900.50"]
    assert combined["status"] == "suggested" and combined["options"][0]["kind"] == "combined"
    assert numbers(combined["options"][0]) == ["BNK-1003", "BNK-1004", "BNK-1005"]
    ambiguous = lines["-540.00"]
    assert ambiguous["status"] == "suggested"
    assert sorted(numbers(o)[0] for o in ambiguous["options"]) == ["BNK-1007", "BNK-1008"]

    assert lines["-678.00"]["status"] == "unmatched"  # $3 off: never matched
    assert lines["-2399.99"]["status"] == "unmatched"
    assert await status_of(session, "BNK-1006") == InvoiceStatus.APPROVED_FOR_PAYMENT

    detail = await statement(client, auth, statement_id)
    assert detail["waiting"] is True and detail["processing"] is False
    assert detail["counts"] == {"matched": 1, "suggested": 3, "unmatched": 2}
    assert model.received == []  # no leftover line had a candidate, so no AI cost
    # The automatic match is the system's, with an audit row for the invoice and the line.
    actions = await session.scalars(
        select(AuditLog.action).where(AuditLog.entity_id == str(invoice_id("BNK-1001")))
    )
    assert "invoice.paid" in actions.all()


@pytest.mark.usefixtures("demo")
async def test_r35_confirming_marks_invoices_paid_with_audit(client, auth, session):
    statement_id, lines = await imported(client, auth)

    window = lines["-845.60"]
    response = await client.post(
        f"/bank/matches/{window['id']}/confirm", json={}, headers=auth("approver")
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "matched"
    assert await status_of(session, "BNK-1002") == InvoiceStatus.PAID
    audit = (
        await session.execute(
            select(AuditLog.action, AuditLog.actor_type, AuditLog.actor_id).where(
                AuditLog.entity_id.in_([str(invoice_id("BNK-1002")), window["id"]])
            )
        )
    ).all()
    assert ("invoice.paid", "user", str(APPROVER)) in audit
    assert ("bank.match_confirmed", "user", str(APPROVER)) in audit

    combined = lines["-1900.50"]
    chosen = combined["options"][0]["invoice_ids"]
    response = await client.post(
        f"/bank/matches/{combined['id']}/confirm",
        json={"invoice_ids": chosen},
        headers=auth("manager"),
    )
    assert response.status_code == 200, response.text
    for number in ("BNK-1003", "BNK-1004", "BNK-1005"):
        assert await status_of(session, number) == InvoiceStatus.PAID

    ambiguous = lines["-540.00"]
    url = f"/bank/matches/{ambiguous['id']}/confirm"
    response = await client.post(url, json={}, headers=auth("approver"))
    assert response.status_code == 422  # two candidates: a person must choose
    one = next(o for o in ambiguous["options"] if numbers(o) == ["BNK-1007"])
    response = await client.post(
        url, json={"invoice_ids": one["invoice_ids"]}, headers=auth("approver")
    )
    assert response.status_code == 200, response.text
    assert await status_of(session, "BNK-1007") == InvoiceStatus.PAID
    assert await status_of(session, "BNK-1008") == InvoiceStatus.APPROVED_FOR_PAYMENT

    detail = await statement(client, auth, statement_id)
    assert detail["counts"] == {"matched": 4, "unmatched": 2}
    assert detail["waiting"] is False  # nothing left to decide: the graph has ended


@pytest.mark.usefixtures("demo")
async def test_rejecting_a_suggestion_leaves_the_invoices_unpaid(client, auth, session):
    _, lines = await imported(client, auth)
    combined = lines["-1900.50"]
    response = await client.post(
        f"/bank/matches/{combined['id']}/reject",
        json={"reason": "This was the December rent"},
        headers=auth("approver"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "unmatched" and response.json()["rejected"] is True
    assert await status_of(session, "BNK-1003") == InvoiceStatus.APPROVED_FOR_PAYMENT
    actions = await session.scalars(
        select(AuditLog.action).where(AuditLog.entity_id == combined["id"])
    )
    assert "bank.match_rejected" in actions.all()


@pytest.mark.usefixtures("demo")
async def test_g11_confirm_is_checked_again(client, auth, session):
    _, lines = await imported(client, auth)
    window = lines["-845.60"]
    url = f"/bank/matches/{window['id']}/confirm"
    other = [str(invoice_id("BNK-1006"))]
    response = await client.post(url, json={"invoice_ids": other}, headers=auth("approver"))
    assert response.status_code == 409
    assert response.json()["message"] == "Choose one of the suggested matches"

    # Paid some other way in the meantime: the suggestion no longer holds.
    invoice = await session.get_one(Invoice, invoice_id("BNK-1002"))
    await transition_status(session, invoice, InvoiceStatus.PAID, SYSTEM)
    await session.commit()
    response = await client.post(url, json={}, headers=auth("approver"))
    assert response.status_code == 409
    assert "not approved for payment" in response.json()["message"]


@pytest.mark.usefixtures("demo")
async def test_bank_routes_are_for_approvers_and_managers(client, auth):
    assert (await upload(client, auth, SAMPLE, role="clerk")).status_code == 403
    assert (await upload(client, auth, SAMPLE, role="admin")).status_code == 403
    _, lines = await imported(client, auth)
    url = f"/bank/matches/{lines['-845.60']['id']}/confirm"
    assert (await client.post(url, json={}, headers=auth("clerk"))).status_code == 403
    for path in ("/bank/statements", "/reports/reconciliation"):
        assert (await client.get(path, headers=auth("clerk"))).status_code == 403
        assert (await client.get(path, headers=auth("manager"))).status_code == 200


async def test_r32_bad_csv_lists_row_numbers(client, auth):
    data = b"date,amount,reference,counterparty\n2026-12-01,-5.00,a,b\n2026-13-01,x,a,b\n"
    response = await upload(client, auth, data)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_csv"
    assert body["detail"]["errors"] == [
        "row 3: date '2026-13-01' is not a date like 2026-12-31",
        "row 3: amount 'x' is not a number",
    ]
    missing = await upload(client, auth, b"when,amount\n2026-12-01,-5\n")
    assert missing.json()["message"].startswith("Missing columns: date, reference")


LATE = b"date,amount,reference,counterparty\n2027-01-20,-845.60,Transfer,Northwind Paper Company\n"


async def _late_line(client, auth, fake_llm) -> tuple[str, str]:
    """Exact amount, a vendor like the counterparty, but 39 days late: code cannot match it.

    The fake model's answers need the line's id, which exists only after the import. So at the
    import the AI is unavailable (the line stays unmatched), and the test then runs the graph
    again for the statement with the answers it needs.
    """
    fake_llm(AIUnavailable("not now"))
    response = await upload(client, auth, LATE)
    assert response.status_code == 202, response.text
    statement_id = response.json()["id"]
    line = (await statement(client, auth, statement_id))["lines"][0]
    assert line["status"] == "unmatched"
    return statement_id, line["id"]


@pytest.mark.usefixtures("demo")
async def test_ai_wrong_sum_is_rejected_by_code(client, auth, session, fake_llm):
    statement_id, txn_id = await _late_line(client, auth, fake_llm)
    wrong = [str(invoice_id("BNK-1001"))]  # 1,250.37 for a payment of 845.60
    answer = {"bank_txn_id": txn_id, "invoice_ids": wrong, "reason": "x"}
    model = fake_llm(
        call("find_candidate_invoices", bank_txn_id=txn_id),
        call("propose_payment_match", bank_txn_id=txn_id, invoice_ids=wrong, reason="1250.37"),
        call("MatchSuggestions", items=[answer]),
    )
    await reconcile_runtime.start(uuid.UUID(statement_id), APPROVER)

    line = by_amount(await statement(client, auth, statement_id))["-845.60"]
    assert line["status"] == "unmatched"  # never matched, never even suggested
    assert await status_of(session, "BNK-1001") == InvoiceStatus.APPROVED_FOR_PAYMENT
    refused = await session.scalar(
        select(AuditLog.after).where(
            AuditLog.entity_id == txn_id, AuditLog.action == "bank.suggestion_refused"
        )
    )
    assert refused["problem"] == "The invoices add up to 1,250.37, but the payment is 845.60"
    assert len(model.received) == 3
    run = await session.scalar(select(AgentRun).where(AgentRun.agent == "reconciliation"))
    assert run is not None and run.graph == "reconcile"


@pytest.mark.usefixtures("demo")
async def test_ai_suggestion_is_only_suggested_until_a_person_confirms(
    client, auth, session, fake_llm
):
    statement_id, txn_id = await _late_line(client, auth, fake_llm)
    right = [str(invoice_id("BNK-1002"))]
    fake_llm(
        call("find_candidate_invoices", bank_txn_id=txn_id),
        call("propose_payment_match", bank_txn_id=txn_id, invoice_ids=right, reason="Paid 999.99"),
        call("MatchSuggestions", items=[]),
    )
    await reconcile_runtime.start(uuid.UUID(statement_id), APPROVER)

    line = by_amount(await statement(client, auth, statement_id))["-845.60"]
    assert line["status"] == "suggested" and line["source"] == "ai"
    assert line["options"][0]["kind"] == "ai"
    # G-06: the reason quoted a number from nowhere, so code's own reason is shown instead.
    assert line["options"][0]["reason"].startswith("Suggested by the assistant")
    assert await status_of(session, "BNK-1002") == InvoiceStatus.APPROVED_FOR_PAYMENT

    response = await client.post(
        f"/bank/matches/{txn_id}/confirm", json={}, headers=auth("approver")
    )
    assert response.status_code == 200, response.text
    assert await status_of(session, "BNK-1002") == InvoiceStatus.PAID


@pytest.mark.usefixtures("demo")
async def test_r34_reconciliation_report(client, auth):
    await imported(client, auth)
    response = await client.get("/reports/reconciliation", headers=auth("approver"))
    assert response.status_code == 200, response.text
    report = response.json()
    assert {d["amount"] for d in report["unmatched_debits"]} >= {"-678.00", "-2399.99"}
    unpaid = {item["invoice_number"]: item for item in report["unpaid_approved"]}
    assert "BNK-1001" not in unpaid  # paid by the automatic match
    assert unpaid["BNK-1006"]["days_waiting"] > report["unpaid_after_days"] == 10
    assert report["lines_by_status"] == {"matched": 1, "suggested": 3, "unmatched": 2}
    assert report["invoices_by_status"]["PAID"] == 1
    assert Decimal(unpaid["BNK-1006"]["total"]) == Decimal("675.00")
