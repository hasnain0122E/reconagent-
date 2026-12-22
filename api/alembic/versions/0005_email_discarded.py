"""A person can discard a dispute email draft.

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

NAME = "ck_email_drafts_status"


def _allow(*values: str) -> None:
    allowed = ", ".join(f"'{value}'" for value in values)
    # op.f(): the name is final; the naming convention must not prefix it again.
    op.drop_constraint(op.f(NAME), "email_drafts", type_="check")
    op.create_check_constraint(op.f(NAME), "email_drafts", f"status IN ({allowed})")


def upgrade() -> None:
    _allow("draft", "approved", "sent", "blocked", "discarded")


def downgrade() -> None:
    op.execute("UPDATE email_drafts SET status = 'blocked' WHERE status = 'discarded'")
    _allow("draft", "approved", "sent", "blocked")
