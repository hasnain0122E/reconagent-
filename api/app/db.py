"""Async database engine and session dependency."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings

# psycopg 3 async cannot run on Windows' default Proactor event loop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Neon's pooler (PgBouncer) shares connections, so server-side prepared statements are off.
# connect_timeout is per address: a network with broken IPv6 moves on to IPv4 in seconds,
# instead of waiting about 20 seconds for each IPv6 address of the Neon host.
CONNECT_TIMEOUT = 5
CONNECT_ARGS = {"prepare_threshold": None, "connect_timeout": CONNECT_TIMEOUT}


@lru_cache
def get_engine() -> AsyncEngine:
    # With no DATABASE_URL configured, use an unreachable placeholder so /health
    # reports db=false instead of crashing with a 500.
    url = get_settings().database_url or "postgresql+psycopg://unconfigured:unconfigured@invalid/db"
    return create_async_engine(url, pool_pre_ping=True, connect_args=CONNECT_ARGS)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """A session for work outside a request, such as background processing."""
    async with get_sessionmaker()() as session:
        yield session


class ReportsNotConfigured(Exception):
    """No SELECT-only connection is configured, and reports never fall back to the writer."""


@lru_cache
def get_reports_engine() -> AsyncEngine:
    """G-13: a second engine that logs in as the SELECT-only role reconagent_ro."""
    url = get_settings().reports_url
    if not url:
        raise ReportsNotConfigured("Set REPORTS_DATABASE_URL or REPORTS_DB_PASSWORD")
    return create_async_engine(url, pool_pre_ping=True, connect_args=CONNECT_ARGS)


@asynccontextmanager
async def reports_scope() -> AsyncIterator[AsyncSession]:
    """A read-only session for reports and the Insights Agent's tools."""
    async with AsyncSession(get_reports_engine(), expire_on_commit=False) as session:
        yield session


async def get_reports_session() -> AsyncIterator[AsyncSession]:
    async with reports_scope() as session:
        yield session
