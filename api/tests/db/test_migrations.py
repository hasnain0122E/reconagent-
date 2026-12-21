import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from alembic import command
from app.config import get_settings
from app.models import Base
from tests.conftest import (
    alembic_config,
    branch_lock,
    migrated_database,
    temporary_database,
    to_text,
)


def test_migrations_upgrade_creates_all_tables():
    with temporary_database() as url:
        engine = create_engine(url, poolclass=NullPool)
        with engine.connect() as conn:
            assert inspect(conn).get_table_names() == []

        command.upgrade(alembic_config(url), "0002")
        with branch_lock():  # 0003 changes a role shared by the whole branch
            command.upgrade(alembic_config(url), "head")
        with engine.connect() as conn:
            tables = set(inspect(conn).get_table_names()) - {"alembic_version"}
        assert tables == set(Base.metadata.tables)
        assert len(tables) == 18


def test_models_match_migrations(database_url: URL):
    with create_engine(database_url, poolclass=NullPool).connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_migrations_downgrade_base_leaves_no_tables():
    with migrated_database() as url:
        command.downgrade(alembic_config(url), "base")
        with create_engine(url, poolclass=NullPool).connect() as conn:
            assert inspect(conn).get_table_names() == ["alembic_version"]
            leftovers = "SELECT count(*) FROM pg_proc WHERE proname = 'audit_log_append_only'"
            assert conn.exec_driver_sql(leftovers).scalar() == 0


@pytest.fixture(scope="module")
def readonly(database_url: URL):
    url = database_url.set(
        drivername="postgresql",
        username="reconagent_ro",
        password=get_settings().reports_db_password,
    )
    with psycopg.connect(to_text(url), autocommit=True) as conn:
        yield conn


def test_g13_readonly_role_can_read_reports(readonly):
    assert readonly.execute("SELECT count(*) FROM invoices").fetchone() is not None
    assert readonly.execute("SELECT id, name, role FROM users LIMIT 1") is not None


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO settings (key, value) VALUES ('x', '1')",
        "UPDATE vendors SET name = 'x'",
        "DELETE FROM invoices",
        "SELECT password_hash FROM users",
        "SELECT data FROM invoice_files",
    ],
)
def test_g13_readonly_role_is_denied(readonly, statement):
    # Turn the read-only default off, so this proves the missing grant and not just the default.
    readonly.execute("SET default_transaction_read_only = off")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        readonly.execute(statement)
