"""Keep the vendor name and tax ID as printed, so the checks can run again.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("invoices", sa.Column("vendor_name", sa.String(), nullable=True))
    op.add_column("invoices", sa.Column("vendor_tax_id", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("invoices", "vendor_tax_id")
    op.drop_column("invoices", "vendor_name")
