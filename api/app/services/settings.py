"""Admin-editable business rule settings, stored in the `settings` table."""

import uuid

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Setting
from app.models.enums import ActorType
from app.schemas.settings import RuleSettings
from app.services import audit


async def get_rule_settings(session: AsyncSession) -> RuleSettings:
    rows = (await session.execute(select(Setting.key, Setting.value))).all()
    # Other features also store keys here (for example the model price table).
    known = {key: value for key, value in rows if key in RuleSettings.model_fields}
    return RuleSettings.model_validate(known)


async def update_rule_settings(
    session: AsyncSession, changes: BaseModel, actor_id: uuid.UUID
) -> RuleSettings:
    """Save changed fields and write one audit row. Raises ValidationError if inconsistent."""
    current = await get_rule_settings(session)
    before = current.model_dump()
    new = RuleSettings.model_validate(before | changes.model_dump(exclude_none=True))
    changed = [key for key, value in new.model_dump().items() if value != before[key]]
    if not changed:
        return current

    values = new.model_dump(mode="json")
    for key in changed:
        stmt = insert(Setting).values(key=key, value=values[key], updated_by=actor_id)
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Setting.key],
                set_={"value": values[key], "updated_by": actor_id, "updated_at": func.now()},
            )
        )
    await audit.log(
        session,
        ActorType.USER,
        actor_id,
        "settings",
        "rules",
        "settings.update",
        before={key: before[key] for key in changed},
        after={key: values[key] for key in changed},
    )
    return new
