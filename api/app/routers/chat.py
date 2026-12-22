"""POST /chat: the Insights Agent for managers, as server-sent events (spec 08).

Events: {"type": "status"}, then one {"type": "tool", ...} per report tool call as it happens,
then {"type": "answer", ...InsightAnswer} or {"type": "error", "message"}. The answer text is
sent only after the grounding check (G-06), so nothing unverified is ever shown.
"""

import asyncio
import logging
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel, Field, RootModel

from app.agents.insights import InsightAnswer, answer_question, remember
from app.agents.llm import AIUnavailable
from app.auth.deps import SessionDep, require_roles
from app.db import ReportsNotConfigured, reports_scope, session_scope
from app.guardrails.chat import MAX_QUESTION, refusal
from app.models import User
from app.models.enums import ActorType, Role
from app.services import audit
from app.tools.report_tools import AGENT, ReportRun, tool_context

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])
Manager = Annotated[User, Depends(require_roles(Role.MANAGER))]
HISTORY = 10  # messages kept per user, in memory (one API instance)

_history: defaultdict[uuid.UUID, deque[BaseMessage]] = defaultdict(lambda: deque(maxlen=HISTORY))


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_QUESTION)


class StatusEvent(BaseModel):
    type: Literal["status", "error"]
    message: str


class ToolEvent(BaseModel):
    type: Literal["tool"]
    tool: str
    args: dict[str, Any] = {}


class AnswerEvent(InsightAnswer):
    type: Literal["answer"]


class ChatEvent(
    RootModel[Annotated[StatusEvent | ToolEvent | AnswerEvent, Field(discriminator="type")]]
):
    """One server-sent event of POST /chat (each `data:` line is one of these)."""


def _event(data: dict[str, Any]) -> str:
    event = ChatEvent.model_validate(data)
    return f"data: {event.model_dump_json()}\n\n"


async def _log_refusal(user_id: uuid.UUID, question: str, why: str) -> None:
    async with session_scope() as session:
        await audit.log(
            session,
            ActorType.AGENT,
            AGENT,
            "chat",
            str(user_id),
            "chat.refused",
            after={"question": question[:300], "why": why},
        )
        await session.commit()


async def _answer(
    user_id: uuid.UUID, role: Role, question: str, queue: asyncio.Queue[dict[str, Any] | None]
) -> None:
    """Runs beside the stream; tool calls and the answer arrive on the queue."""
    today = datetime.now(UTC).date()
    try:
        async with session_scope() as session, reports_scope() as reports:
            context = tool_context(session, user_id, role)
            run = ReportRun(reports, today, on_call=queue.put_nowait)
            history = list(_history[user_id])
            answer = await answer_question(session, context, run, question, history, today)
            await session.commit()  # the audit rows of the tool calls
        _history[user_id].extend([HumanMessage(question), remember(answer)])
        await queue.put({"type": "answer", **answer.model_dump(mode="json")})
    except (AIUnavailable, ReportsNotConfigured) as exc:
        await queue.put({"type": "error", "message": f"The assistant is not available: {exc}"})
    except Exception:
        logger.exception("Chat answer failed")
        await queue.put({"type": "error", "message": "The assistant could not answer"})
    finally:
        await queue.put(None)


STREAM = {200: {"model": ChatEvent, "description": "Server-sent events, one ChatEvent each"}}


@router.post("/chat", response_class=StreamingResponse, responses=STREAM)
async def chat(body: ChatIn, user: Manager, session: SessionDep) -> StreamingResponse:
    """G-04: write requests are refused before any model call; the agent refuses off-topic."""
    user_id, role, question = user.id, Role(user.role), body.message.strip()
    await session.rollback()  # no transaction stays open while the answer streams

    async def events() -> AsyncIterator[str]:
        yield _event({"type": "status", "message": "Reading the reports"})
        if why := refusal(question):
            await _log_refusal(user_id, question, why)
            yield _event(
                {"type": "answer", **InsightAnswer(answer_text=why, refused=True).model_dump()}
            )
            return
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        task = asyncio.create_task(_answer(user_id, role, question, queue))
        while (event := await queue.get()) is not None:
            yield _event(event)
        await task

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)
