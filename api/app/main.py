import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import errors
from app.config import get_settings
from app.db import get_session
from app.graphs import runtime
from app.graphs.checkpointer import open_checkpointer
from app.graphs.invoice_graph import build_graph
from app.routers import (
    approvals,
    auth,
    emails,
    exceptions,
    invoices,
    payments,
    purchase_orders,
    settings,
    users,
    vendors,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """The invoice graph with its checkpoints in Neon, so paused invoices survive a restart."""
    url = get_settings().database_url_direct
    if not url:
        logger.warning("DATABASE_URL_DIRECT is not set: invoice graph state is kept in memory")
        runtime.set_graph(build_graph(InMemorySaver()))
        yield
        return
    async with open_checkpointer(url) as checkpointer:
        runtime.set_graph(build_graph(checkpointer))
        recovery = asyncio.create_task(runtime.recover())  # does not hold up startup
        yield
        recovery.cancel()
    runtime.set_graph(None)


app = FastAPI(title="ReconAgent API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

errors.install(app)
ROUTERS = (auth, users, settings, vendors, purchase_orders, invoices, exceptions, emails, approvals)
for module in (*ROUTERS, payments):
    app.include_router(module.router)


class HealthResponse(BaseModel):
    status: str
    db: bool


@app.get("/health", response_model=HealthResponse)
async def health(session: AsyncSession = Depends(get_session)) -> HealthResponse:
    try:
        await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return HealthResponse(status="ok", db=db_ok)
