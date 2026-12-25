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
from app.graphs import reconcile_graph, reconcile_runtime, runtime
from app.graphs.checkpointer import open_checkpointer
from app.graphs.invoice_graph import build_graph
from app.logging_config import RequestIdMiddleware, configure_logging
from app.routers import (
    approvals,
    auth,
    bank,
    chat,
    emails,
    exceptions,
    invoices,
    payments,
    purchase_orders,
    reports,
    settings,
    users,
    vendors,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """The graphs with their checkpoints in Neon, so paused work survives a restart."""
    url = get_settings().database_url_direct
    if not url:
        logger.warning("DATABASE_URL_DIRECT is not set: invoice graph state is kept in memory")
        memory = InMemorySaver()
        runtime.set_graph(build_graph(memory))
        reconcile_runtime.set_graph(reconcile_graph.build_graph(memory))
        yield
        return
    async with open_checkpointer(url) as checkpointer:
        runtime.set_graph(build_graph(checkpointer))
        reconcile_runtime.set_graph(reconcile_graph.build_graph(checkpointer))
        # Neither holds up startup.
        recovery = [
            asyncio.create_task(runtime.recover()),
            asyncio.create_task(reconcile_runtime.recover()),
        ]
        yield
        for task in recovery:
            task.cancel()
    runtime.set_graph(None)
    reconcile_runtime.set_graph(None)


configure_logging()
app = FastAPI(title="ReconAgent API", lifespan=lifespan)

app.add_middleware(RequestIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

errors.install(app)
ROUTERS = (auth, users, settings, vendors, purchase_orders, invoices, exceptions, emails, approvals)
for module in (*ROUTERS, payments, bank, reports, chat):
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
