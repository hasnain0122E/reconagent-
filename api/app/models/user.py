from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, Money, UUIDMixin, one_of
from app.models.enums import Role


class User(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", tuple(Role)),)

    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    # NULL = use the role default (see services/settings.py::approval_limit_for).
    approval_limit: Mapped[Money | None]
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
