"""Append-only audit log (G-19). This module only inserts; there is no update or delete."""

import uuid
from typing import Any

from pydantic_core import to_jsonable_python
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.models.enums import ActorType


async def log(
    session: AsyncSession,
    actor_type: ActorType,
    actor_id: uuid.UUID | str | None,
    entity: str,
    entity_id: uuid.UUID | str,
    action: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    """Add one audit row to the caller's transaction, so it commits with the change itself."""
    row = AuditLog(
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id is not None else None,
        entity=entity,
        entity_id=str(entity_id),
        action=action,
        before=to_jsonable_python(before),
        after=to_jsonable_python(after),
    )
    session.add(row)
    await session.flush()
    return row
