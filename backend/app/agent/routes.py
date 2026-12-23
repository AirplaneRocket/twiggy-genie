import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.agent.genie import get_genie, sse
from app.agent.ratelimit import chat_global_limiter, chat_user_limiter
from app.auth.deps import bearer_token, current_user
from app.core import cart as cart_svc
from app.db import load_user, sessions
from app.models import User

router = APIRouter(prefix="/agent", tags=["agent"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


def _cart_snapshot(user_id: int) -> dict:
    with sessions.factory() as db:
        return cart_svc.view_cart(db, load_user(db, user_id)).model_dump()


@router.post("/chat")
async def chat(body: ChatIn, request: Request, user: User = Depends(current_user)):
    if not chat_user_limiter.allow(str(user.id)) or not chat_global_limiter.allow("all"):
        raise HTTPException(429, "Too many messages; please wait a minute.")
    token = bearer_token(request) or ""
    user_id = user.id

    async def stream():
        async for ev in get_genie().run_turn(user_id, token, body.session_id, body.message.strip()):
            if ev["type"] == "cart_changed":
                snap = await anyio.to_thread.run_sync(_cart_snapshot, user_id)
                yield sse({"type": "cart", "cart": snap})
                continue
            yield sse(ev)

    return EventSourceResponse(stream())
