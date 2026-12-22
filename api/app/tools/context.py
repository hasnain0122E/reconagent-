"""G-10 and G-19: every tool runs as a user, checks their role and leaves an audit row."""

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ActorType, Role
from app.services import audit


class ToolDenied(Exception):
    pass


@dataclass
class ToolContext:
    session: AsyncSession
    user_id: uuid.UUID
    role: Role
    agent: str
    results: list[Any] = field(default_factory=list)  # what the agent saw, for grounding (G-06)

    async def authorize(self, tool: str, args: dict[str, Any], *roles: Role) -> None:
        allowed = self.role in roles
        await audit.log(
            self.session,
            ActorType.AGENT,
            self.agent,
            "tool",
            tool,
            "tool.call" if allowed else "tool.denied",
            after={"args": args, "user_id": self.user_id},
        )
        if not allowed:
            raise ToolDenied(f"Role {self.role} may not use {tool}")
