"""Shared fixtures.

Database tests use the Neon `test` branch (TEST_DATABASE_URL). Each pytest worker clones its own
temporary database there from a migrated and seeded template, and drops it at the end. Each test
runs in a transaction that is rolled back, so tests cannot affect each other.
"""

import asyncio
import hashlib
import os
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from psycopg import sql
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.config import Settings, get_settings

API_DIR = Path(__file__).resolve().parents[1]
TEMPLATE_PREFIX = "reconagent_template_"
TEST_URL = Settings().test_database_url

# Tests never use the real secrets. The role password is derived from the test URL, so every
# run against the same Neon branch (local or CI) agrees on it.
os.environ["JWT_SECRET"] = "test-only-secret-" + "x" * 32
os.environ["REPORTS_DB_PASSWORD"] = "Ro1-" + hashlib.sha256(TEST_URL.encode()).hexdigest()
os.environ["GROQ_API_KEY"] = "test-not-a-key"
os.environ["LANGSMITH_TRACING"] = "false"
get_settings.cache_clear()

from app.agents import llm  # noqa: E402
from app.auth.rate_limit import login_limiter  # noqa: E402
from app.auth.security import create_access_token  # noqa: E402
from app.db import get_session  # noqa: E402
from app.graphs import invoice_graph, reconcile_graph, reconcile_runtime, runtime  # noqa: E402
from app.graphs.checkpointer import open_checkpointer  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.services import mailer  # noqa: E402
from scripts.seed import SEED_DIR, seed, seed_id  # noqa: E402
from tests.fake_llm import FakeChat  # noqa: E402


def _direct_test_url() -> URL:
    if not TEST_URL:
        message = "TEST_DATABASE_URL is not set"
        # A silent skip in CI would look like a pass.
        pytest.fail(message) if os.getenv("CI") else pytest.skip(message)
    url = make_url(TEST_URL)
    return url.set(host=(url.host or "").replace("-pooler.", "."))


def to_text(url: URL) -> str:
    return url.render_as_string(hide_password=False)


@contextmanager
def _admin() -> Iterator[psycopg.Connection]:
    dsn = to_text(_direct_test_url().set(drivername="postgresql"))
    with psycopg.connect(dsn, autocommit=True) as conn:
        yield conn


@contextmanager
def branch_lock() -> Iterator[psycopg.Connection]:
    """One holder per Neon branch. Needed because roles and templates are shared by all runs."""
    with _admin() as conn:
        conn.execute("SELECT pg_advisory_lock(20260003)")  # released when conn closes
        yield conn


def _create_database(conn: psycopg.Connection, template: str = "template0") -> str:
    name = f"reconagent_test_{uuid.uuid4().hex[:12]}"
    create = sql.SQL("CREATE DATABASE {} TEMPLATE {}")
    conn.execute(create.format(sql.Identifier(name), sql.Identifier(template)))
    return name


def _drop_database(name: str) -> None:
    with _admin() as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@contextmanager
def temporary_database() -> Iterator[URL]:
    """An empty database, dropped at the end."""
    with _admin() as conn:
        name = _create_database(conn)
    try:
        yield _direct_test_url().set(database=name)
    finally:
        _drop_database(name)


def alembic_config(url: URL) -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["url"] = to_text(url)
    config.attributes["skip_logging"] = True
    return config


def _template_name() -> str:
    """Changes whenever a migration, the seed code, the seed data or the role password does."""
    digest = hashlib.sha256(b"v3" + os.environ["REPORTS_DB_PASSWORD"].encode())
    sources = [
        *sorted((API_DIR / "alembic" / "versions").glob("*.py")),
        API_DIR / "scripts" / "seed.py",
        API_DIR / "app" / "graphs" / "checkpointer.py",
        *sorted(SEED_DIR.glob("*.csv")),
    ]
    for path in sources:
        digest.update(path.name.encode() + path.read_bytes().replace(b"\r\n", b"\n"))
    return f"{TEMPLATE_PREFIX}{digest.hexdigest()[:16]}"


async def _seed_database(url: URL) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    async with AsyncSession(engine) as session:
        await seed(session)
        await session.commit()
    await engine.dispose()
    # The checkpoint tables too: their setup builds indexes CONCURRENTLY, which would wait
    # forever for the open transaction of a running test.
    async with open_checkpointer(to_text(url)):
        pass


def ensure_template(conn: psycopg.Connection) -> str:
    """Build the migrated and seeded template once; later runs clone it in a second or two.

    It is built under a temporary name and renamed at the end, so a run that is stopped halfway
    can never leave a broken template behind. The caller holds the branch lock.
    """
    name = _template_name()
    building = f"{TEMPLATE_PREFIX}building"
    drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)")
    query = "SELECT datname FROM pg_database WHERE starts_with(datname, %s)"
    existing = {row[0] for row in conn.execute(query, [TEMPLATE_PREFIX])}
    if name in existing:
        return name
    for old in existing:
        conn.execute(drop.format(sql.Identifier(old)))
    conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(building)))
    url = _direct_test_url().set(database=building)
    command.upgrade(alembic_config(url), "head")
    asyncio.run(_seed_database(url))
    # Neon's monitoring connects to every database, and Postgres will not clone one in use.
    close = sql.SQL("ALTER DATABASE {} WITH ALLOW_CONNECTIONS false")
    conn.execute(close.format(sql.Identifier(building)))
    conn.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE datname = %s AND usename = current_user",
        [building],
    )
    rename = sql.SQL("ALTER DATABASE {} RENAME TO {}")
    conn.execute(rename.format(sql.Identifier(building), sql.Identifier(name)))
    return name


@contextmanager
def migrated_database() -> Iterator[URL]:
    """A private copy of the migrated and seeded template, dropped at the end."""
    with branch_lock() as conn:
        name = _create_database(conn, template=ensure_template(conn))
    try:
        yield _direct_test_url().set(database=name)
    finally:
        _drop_database(name)


@pytest.fixture(scope="session")
def database_url() -> Iterator[URL]:
    with migrated_database() as url:
        yield url


@pytest.fixture(scope="session")
async def _connection(database_url: URL) -> AsyncIterator[AsyncConnection]:
    """One connection for the whole run: opening one to Neon is slow."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        # Each test is one long transaction that is rolled back; Neon must not end it for idling.
        await connection.exec_driver_sql("SET idle_in_transaction_session_timeout = 0")
        await connection.commit()
        yield connection
    await engine.dispose()


@pytest.fixture
async def session(_connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    """Seeded database. Commits inside a test become savepoints and are rolled back after it."""
    transaction = await _connection.begin()
    try:
        async with AsyncSession(
            _connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as test_session:
            yield test_session
    finally:
        await transaction.rollback()


@pytest.fixture(autouse=True)
def _reset_login_limiter() -> Iterator[None]:
    login_limiter.reset()
    yield
    login_limiter.reset()


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app.dependency_overrides[get_session] = lambda: session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides.clear()


@pytest.fixture
def background_session(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The graphs run with the test's session, so their work is rolled back too.

    Its checkpoints are kept in memory. tests/db/test_checkpoints.py uses Postgres.
    """

    @asynccontextmanager
    async def scope() -> AsyncIterator[AsyncSession]:
        yield session

    monkeypatch.setattr(invoice_graph, "session_scope", scope)
    monkeypatch.setattr(reconcile_graph, "session_scope", scope)
    runtime.set_graph(invoice_graph.build_graph(InMemorySaver()))
    reconcile_runtime.set_graph(reconcile_graph.build_graph(InMemorySaver()))
    yield
    runtime.set_graph(None)
    reconcile_runtime.set_graph(None)


@pytest.fixture
def sent_mail(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Emails that would have gone to Mailtrap."""
    outbox: list[dict[str, str]] = []

    async def send(to: str, subject: str, body: str, message_id: str) -> None:
        outbox.append({"to": to, "subject": subject, "body": body, "message_id": message_id})

    monkeypatch.setattr(mailer, "send", send)
    return outbox


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeChat]:
    """fake_llm(answer, answer, ...) replaces every model with one that gives these answers."""

    def install(*answers: object) -> FakeChat:
        model = FakeChat(answers=list(answers), received=[])
        monkeypatch.setattr(llm, "build_model", lambda tier: model)
        return model

    return install


def user_id(role: str) -> uuid.UUID:
    return seed_id("user", f"{role}@demo.local")


@pytest.fixture
def auth() -> Callable[[str], dict[str, str]]:
    """auth("clerk") -> Authorization header for that demo user."""

    def headers(role: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(user_id(role), role)}"}

    return headers


@pytest.fixture
async def get_user(session: AsyncSession) -> Callable:
    async def load(role: str) -> User:
        return await session.get_one(User, user_id(role))

    return load
