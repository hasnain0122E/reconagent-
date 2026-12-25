import uuid
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.auth.deps import AnyRole, SessionDep
from app.auth.rate_limit import login_limiter
from app.auth.security import create_access_token, verify_password
from app.models import User
from app.models.enums import Role

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    # Plain str: EmailStr rejects the reserved ".local" domain used by the demo accounts.
    email: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    role: Role


class MeOut(UserOut):
    email: str
    approval_limit: Decimal | None


class LoginResponse(BaseModel):
    access_token: str
    user: UserOut


@router.post("/login")
async def login(body: LoginRequest, session: SessionDep) -> LoginResponse:
    email = body.email.strip().lower()
    if retry := login_limiter.retry_after(email):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed login attempts. Try again in a minute.",
            headers={"Retry-After": str(retry)},
        )
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    password_ok = verify_password(body.password, user.password_hash if user else None)
    if user is None or not password_ok or not user.is_active:
        login_limiter.record_failure(email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    login_limiter.clear(email)
    return LoginResponse(
        access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user)
    )


@router.get("/me")
async def me(user: AnyRole) -> MeOut:
    return MeOut.model_validate(user)
