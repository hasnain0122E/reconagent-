"""Route dependencies for login and roles (G-18)."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import InvalidToken, decode_user_id
from app.db import get_session
from app.models import User
from app.models.enums import Role

SessionDep = Annotated[AsyncSession, Depends(get_session)]
_bearer = HTTPBearer(auto_error=False)


async def current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """Load the user on every request, so a disabled user or changed role applies at once."""
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Not logged in or session expired",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        user_id = decode_user_id(credentials.credentials)
    except InvalidToken as exc:
        raise unauthorized from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_roles(*roles: Role) -> Callable[..., Awaitable[User]]:
    """Dependency that lets only the given roles through. Roles are never implied."""

    async def guard(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this")
        return user

    return guard


# Explicit role dependency for routes open to every authenticated role (G-18).
AnyRole = Annotated[User, Depends(require_roles(*Role))]
