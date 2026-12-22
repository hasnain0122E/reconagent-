"""Graph checkpoints in Neon, so a paused invoice survives a restart (T-13)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.db import CONNECT_TIMEOUT

# Own schema: the checkpoint tables are managed by LangGraph, not by our migrations.
SCHEMA = "langgraph"


def plain_url(url: str) -> str:
    """psycopg wants postgresql://, SQLAlchemy's form has the driver in it."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


@asynccontextmanager
async def open_checkpointer(url: str) -> AsyncIterator[AsyncPostgresSaver]:
    """A pool on the direct (not pooled) URL; Neon closes idle connections, so each is checked."""
    conninfo = plain_url(url)
    async with await psycopg.AsyncConnection.connect(conninfo, autocommit=True) as conn:
        await conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    pool = AsyncConnectionPool(
        conninfo,
        min_size=1,
        max_size=5,
        open=False,
        check=AsyncConnectionPool.check_connection,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
            "connect_timeout": CONNECT_TIMEOUT,
        },
    )
    async with pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        yield saver
