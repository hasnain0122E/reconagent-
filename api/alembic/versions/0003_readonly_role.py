"""SELECT-only role reconagent_ro for the report tools (G-13).

Access is granted table by table, not with default privileges, so new tables (for example
the LangGraph checkpoints) stay hidden until a migration grants them on purpose.
users.password_hash and invoice_files (file bytes) are never readable.

Revision ID: 0003
Revises: 0002
"""

from psycopg import sql

from alembic import op
from app.config import get_settings

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

ROLE = "reconagent_ro"
REPORT_TABLES = (
    "vendors",
    "purchase_orders",
    "po_lines",
    "goods_receipts",
    "grn_lines",
    "invoices",
    "invoice_lines",
    "match_results",
    "exceptions",
    "approvals",
    "bank_statements",
    "bank_transactions",
    "agent_runs",
    "audit_log",
    "settings",
)
USER_COLUMNS = "id, name, role, is_active"


def _role_exists() -> bool:
    query = f"SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}'"
    return op.get_bind().exec_driver_sql(query).scalar() is not None


def upgrade() -> None:
    password = get_settings().reports_db_password
    if not password:
        raise RuntimeError("REPORTS_DB_PASSWORD is not set (see api/.env.example)")

    # Roles belong to the whole Neon branch, not one database, so it may already exist.
    verb = "ALTER" if _role_exists() else "CREATE"
    raw = op.get_bind().connection.driver_connection
    raw.execute(
        sql.SQL("{} ROLE {} WITH LOGIN PASSWORD {}").format(
            sql.SQL(verb), sql.Identifier(ROLE), sql.Literal(password)
        )
    )
    op.execute(f"ALTER ROLE {ROLE} SET default_transaction_read_only = on")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    op.execute(f"GRANT SELECT ON {', '.join(REPORT_TABLES)} TO {ROLE}")
    op.execute(f"GRANT SELECT ({USER_COLUMNS}) ON users TO {ROLE}")


def downgrade() -> None:
    # The role itself stays: other databases on the same branch may still use it.
    op.execute(f"REVOKE SELECT ({USER_COLUMNS}) ON users FROM {ROLE}")
    op.execute(f"REVOKE SELECT ON {', '.join(REPORT_TABLES)} FROM {ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {ROLE}")
