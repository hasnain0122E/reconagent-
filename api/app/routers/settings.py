from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError

from app.auth.deps import CurrentUser, SessionDep, require_roles
from app.models import User
from app.models.enums import Role
from app.schemas.settings import RuleSettings, RuleSettingsUpdate
from app.services.settings import get_rule_settings, update_rule_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
async def read_settings(_: CurrentUser, session: SessionDep) -> RuleSettings:
    """Any logged-in user can read the rules, because the UI explains limits with them."""
    return await get_rule_settings(session)


@router.put("")
async def write_settings(
    body: RuleSettingsUpdate,  # type: ignore[valid-type]
    session: SessionDep,
    admin: Annotated[User, Depends(require_roles(Role.ADMIN))],
) -> RuleSettings:
    try:
        rules = await update_rule_settings(session, body, admin.id)
    except ValidationError as exc:
        message = "; ".join(error["msg"] for error in exc.errors())
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message) from exc
    await session.commit()
    return rules
