"""Communication Agent: drafts a dispute email. Code picks the recipient and checks the text."""

import json
import uuid

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.extraction import as_data, ask
from app.agents.llm import TokenBudget, agent_run, load_prompt
from app.guardrails.email_rules import email_problems
from app.guardrails.grounding import ungrounded

AGENT = "communication"
MAX_ATTEMPTS = 2  # G-06, G-07: regenerate once


class EmailDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(max_length=200)
    body: str = Field(max_length=4000)


def draft_problems(
    draft: EmailDraft, to_email: str, vendor_email: str | None, facts: list
) -> list[str]:
    problems = email_problems(draft.subject, draft.body, to_email, vendor_email)
    missing = ungrounded(f"{draft.subject}\n{draft.body}", facts)
    if missing:
        problems.append(f"It uses numbers that are not in the facts: {', '.join(missing)}")
    return problems


async def draft_email(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    vendor_name: str,
    vendor_email: str,
    template: str,
    facts: list[dict],
    budget: TokenBudget,
) -> tuple[EmailDraft | None, list[str]]:
    """The draft and the rules it breaks: none when it may be shown for approval.

    After two tries the last draft is returned with its problems, so a person can rewrite it.
    None only when no usable text came back at all.
    """
    request = f"Template:\n{template}\n\nFacts:\n" + as_data(
        json.dumps({"vendor_name": vendor_name, "facts": facts}, default=str, indent=1)
    )
    messages = [SystemMessage(load_prompt("communication")), HumanMessage(request)]
    problems: list[str] = ["No draft was returned"]
    last: EmailDraft | None = None
    for _ in range(MAX_ATTEMPTS):
        async with agent_run(session, AGENT, "small", budget, invoice_id, graph="invoice") as call:
            answer = await ask(call, EmailDraft, messages)
        if answer.value is None:
            problems = [answer.error or "No draft was returned"]
        else:
            last = answer.value
            problems = draft_problems(last, vendor_email, vendor_email, facts)
            if not problems:
                return last, []
        messages = [*messages, HumanMessage("Write it again. Problems: " + "; ".join(problems))]
    return last, problems
