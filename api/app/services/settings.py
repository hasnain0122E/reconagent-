"""Admin-editable business rule settings, stored in the `settings` table."""

import uuid
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings as get_env_settings
from app.models import Setting, User
from app.models.enums import ActorType, Role
from app.services import audit

Fraction = Annotated[Decimal, Field(ge=0, le=1)]
Amount = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Days = Annotated[int, Field(ge=0, le=365)]


class RuleSettings(BaseModel):
    """Defaults from specs/00-product.md. A row in `settings` overrides its field."""

    model_config = ConfigDict(extra="forbid")

    price_tolerance_pct: Fraction = Decimal("0.02")  # R-15
    price_tolerance_abs: Amount = Decimal("5")  # R-15
    total_tolerance_pct: Fraction = Decimal("0.01")  # R-17
    total_tolerance_abs: Amount = Decimal("25")  # R-17
    po_required_over: Amount = Decimal("500")  # R-14
    approver_limit: Amount = Decimal("5000")  # R-29
    dual_approval_over: Amount = Decimal("20000")  # SD-2
    near_dup_days: Days = 7  # R-13
    bank_date_window_days: Days = 5  # R-32
    unpaid_alert_days: Days = 10  # R-34
    monthly_ai_budget_usd: Amount = Field(  # G-15
        default_factory=lambda: get_env_settings().monthly_ai_budget_usd
    )

    @model_validator(mode="after")
    def _limits_in_order(self) -> "RuleSettings":
        if self.approver_limit > self.dual_approval_over:
            raise ValueError("approver_limit cannot be higher than dual_approval_over")
        return self


# Same fields, all optional: a missing or null field keeps its current value.
RuleSettingsUpdate = create_model(
    "RuleSettingsUpdate",
    __config__=ConfigDict(extra="forbid"),
    **{
        name: (Annotated[field.annotation, *field.metadata] | None, None)
        for name, field in RuleSettings.model_fields.items()
    },
)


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


def approval_limit_for(user: User, rules: RuleSettings) -> Decimal | None:
    """Highest amount this user may approve (R-29). None = no limit; 0 = cannot approve.

    A limit set on the user wins over the `approver_limit` setting.
    """
    if user.role == Role.MANAGER:
        return None
    if user.role == Role.APPROVER:
        return rules.approver_limit if user.approval_limit is None else user.approval_limit
    return Decimal(0)
