"""User administration (admin only). Passwords are hashed and never returned."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.deps import SessionDep, require_roles
from app.auth.security import hash_password
from app.models import User
from app.models.enums import ActorType, Role
from app.services import audit

router = APIRouter(prefix="/users", tags=["users"])
Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]
FIELDS = ("email", "name", "role", "approval_limit", "is_active")


class UserAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    role: Role
    approval_limit: Decimal | None
    is_active: bool
    created_at: datetime


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$")
    name: str = Field(min_length=1, max_length=100)
    role: Role
    password: str = Field(min_length=8, max_length=200)
    approval_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)

    @field_validator("email")
    @classmethod
    def lower(cls, value: str) -> str:
        return value.strip().lower()


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    role: Role | None = None
    approval_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    is_active: bool | None = None


def _snapshot(user: User) -> dict[str, object]:
    return {name: getattr(user, name) for name in FIELDS}


@router.get("")
async def list_users(_: Admin, session: SessionDep) -> list[UserAdminOut]:
    users = await session.scalars(select(User).order_by(User.role, User.email))
    return [UserAdminOut.model_validate(user) for user in users]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, admin: Admin, session: SessionDep) -> UserAdminOut:
    user = User(**body.model_dump(exclude={"password"}), password_hash=hash_password(body.password))
    try:
        async with session.begin_nested():  # a duplicate must not break the transaction
            session.add(user)
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email exists") from exc
    await audit.log(
        session, ActorType.USER, admin.id, "user", user.id, "user.created", after=_snapshot(user)
    )
    await session.commit()
    return UserAdminOut.model_validate(user)


@router.patch("/{user_id}")
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, admin: Admin, session: SessionDep
) -> UserAdminOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    changes = body.model_dump(exclude_unset=True)
    if user.id == admin.id and (
        changes.get("is_active") is False or changes.get("role", Role.ADMIN) != Role.ADMIN
    ):
        # The last admin must not lock everyone out of the settings.
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot remove your own admin access")
    before = _snapshot(user)
    for name, value in changes.items():
        setattr(user, name, value)
    await session.flush()
    await audit.log(
        session, ActorType.USER, admin.id, "user", user.id, "user.updated", before, _snapshot(user)
    )
    await session.commit()
    return UserAdminOut.model_validate(user)
