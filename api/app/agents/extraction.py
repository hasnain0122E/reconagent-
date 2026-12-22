"""Extraction Agent: reads the document and returns an InvoiceExtract. It decides nothing.

Scans take two steps: the pages are copied to text first, and the text is then read like that of
any other invoice. Asked to do both at once, the vision model left out most fields. It also means
that masking (G-03) and the injection check (G-02) see the text of a scan before extraction.
"""

import base64
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from groq import APIError, BadRequestError
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm import AgentCall, AIUnavailable, TokenBudget, agent_run, load_prompt
from app.domain.arithmetic import recompute
from app.guardrails.pii import mask_bank_numbers
from app.schemas.invoice import InvoiceExtract, Transcript

AGENT = "extraction"
MAX_IMAGES = 3  # Groq's limit per request
MAX_ATTEMPTS = 2  # R-05: one retry


@dataclass(frozen=True)
class Answer[T: BaseModel]:
    value: T | None
    error: str = ""  # why there is no valid value


def as_data(text: str) -> str:
    """Masked (G-03) and inside tags that the text cannot close itself (G-02)."""
    text = re.sub(r"</?\s*invoice_data\s*>", "", text, flags=re.IGNORECASE)
    return f"<invoice_data>\n{mask_bank_numbers(text)}\n</invoice_data>"


async def ask[T: BaseModel](
    call: AgentCall, schema: type[T], messages: Sequence[BaseMessage]
) -> Answer[T]:
    # Not "function_calling": with it, Qwen left the whole header empty on some invoices.
    model = call.model.with_structured_output(schema, method="json_schema", include_raw=True)
    try:
        answer = await model.ainvoke(messages, config=call.config)
    except BadRequestError as exc:  # Groq itself rejects output that does not fit the schema
        return Answer(None, str(exc)[:500])
    except APIError as exc:  # still failing after the client's own retries (G-16)
        raise AIUnavailable("The AI service did not answer") from exc
    if answer["parsed"] is None:
        return Answer(None, str(answer["parsing_error"] or "no data returned")[:500])
    return Answer(answer["parsed"])


def _with_problem(messages: list[BaseMessage], problem: str) -> list[BaseMessage]:
    """The same request again, with what was wrong with the last answer."""
    note = (
        f"Your last answer had this problem:\n{as_data(problem)}\n"
        "Read the document again and return the complete data. Copy what is printed, even if the "
        "printed sums are wrong."
    )
    return [*messages, HumanMessage(note)]


async def transcribe_pages(
    session: AsyncSession, images: list[bytes], invoice_id: uuid.UUID, budget: TokenBudget
) -> Transcript | None:
    """The text on scanned pages. The bank details in the picture itself cannot be masked."""
    parts: list[str | dict] = [{"type": "text", "text": "Copy the text of these pages."}]
    for image in images:
        url = "data:image/png;base64," + base64.b64encode(image).decode()
        parts.append({"type": "image_url", "image_url": {"url": url}})
    messages = [SystemMessage(load_prompt("transcription")), HumanMessage(parts)]
    for _ in range(MAX_ATTEMPTS):
        async with agent_run(
            session, AGENT, "main", budget, invoice_id, graph="invoice", images=True
        ) as call:
            answer = await ask(call, Transcript, messages)
        if answer.value:
            return answer.value
    return None


async def extract_once(
    session: AsyncSession,
    text: str,
    invoice_id: uuid.UUID,
    budget: TokenBudget,
    problem: str = "",
) -> Answer[InvoiceExtract]:
    """One reading of the invoice text. `problem` is what was wrong with the last one (R-05)."""
    messages: list[BaseMessage] = [
        SystemMessage(load_prompt("extraction")),
        HumanMessage(as_data(text)),
    ]
    if problem:
        messages = _with_problem(messages, problem)
    async with agent_run(session, AGENT, "main", budget, invoice_id, graph="invoice") as call:
        return await ask(call, InvoiceExtract, messages)


def sum_problems(extract: InvoiceExtract) -> str:
    """R-08 differences, worded for the model. Empty when the sums agree."""
    return "; ".join(
        f"{m.field} is {m.stated} but the numbers you returned give {m.computed}"
        for m in recompute(extract).mismatches
    )
