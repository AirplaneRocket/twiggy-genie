import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator

from sqlalchemy.exc import OperationalError
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent.genie import shutdown_genie
from app.agent.routes import router as agent_router
from app.api.commerce import router as commerce_router
from app.api.events import router as events_router
from app.auth.routes import router as auth_router
from app.config import get_settings
from app.core.errors import DomainError
from app.core.simulator import run_ticker
from app.db import SessionLocal, engine
from app.mcp_server import BearerAuthMiddleware, build_mcp, mcp_asgi

log = logging.getLogger(__name__)


def init_db() -> None:
    from app.models import Base
    from app.seed import seed

    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        seed(s)


def init_db_with_retry(work=None, attempts: int = 4, sleep=time.sleep):
    """Creating tables and seeding are idempotent, so a connection dropped during startup (Supabase's pooler
    or a network blip) is retried with backoff instead of crashing the server."""
    work = work or init_db
    for attempt in range(1, attempts + 1):
        try:
            return work()
        except OperationalError:
            if attempt == attempts:
                raise
            log.warning("database unavailable during startup (attempt %s/%s); retrying", attempt, attempts)
            sleep(2.0 * attempt)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.INIT_DB:
        await asyncio.to_thread(init_db_with_retry)
    ticker = asyncio.create_task(run_ticker(SessionLocal)) if settings.RUN_BACKGROUND else None
    mcp = build_mcp()
    mcp_asgi.inner = BearerAuthMiddleware(mcp.streamable_http_app())
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        mcp_asgi.inner = None
        await shutdown_genie()
        if ticker:
            ticker.cancel()


app = FastAPI(title="Twiggy API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=False,
    allow_methods=["*"], allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(events_router)
app.include_router(agent_router)


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=404 if exc.code == "NOT_FOUND" else 409, content=exc.to_dict())


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


# Registered last: serves exactly /mcp (no /mcp -> /mcp/ redirect); unmatched paths fall through to it.
app.mount("/", mcp_asgi)
