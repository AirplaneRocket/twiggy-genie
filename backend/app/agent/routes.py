import logging

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.agent import voice
from app.agent.genie import get_genie, sse
from app.agent.ratelimit import chat_global_limiter, chat_user_limiter
from app.auth.deps import bearer_token, current_user
from app.auth.service import resolve_token
from app.core import cart as cart_svc
from app.db import load_user, sessions
from app.models import User

router = APIRouter(prefix="/agent", tags=["agent"])
log = logging.getLogger(__name__)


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


def _signed_in_user_id(token: str) -> int | None:
    """Resolve the token in a short session that is closed again before the upload is read."""
    with sessions.factory() as db:
        user = resolve_token(db, token)
        return user.id if user else None


@router.post("/transcribe")
async def transcribe(request: Request):
    """Body: one recorded audio clip (Content-Type audio/webm, audio/mp4, ...). Returns {"text": transcript}.

    No database connection is held while the clip uploads or while Gemini transcribes it."""
    user_id = await anyio.to_thread.run_sync(_signed_in_user_id, bearer_token(request) or "")
    if user_id is None:
        raise HTTPException(401, "Missing or invalid bearer token", headers={"WWW-Authenticate": "Bearer"})
    if not chat_user_limiter.allow(str(user_id)) or not chat_global_limiter.allow("all"):
        raise HTTPException(429, "Too many messages; please wait a minute.")
    mime = voice.base_mime(request.headers.get("content-type", ""))
    if mime is None:
        raise HTTPException(415, "Send the recording as audio (webm, ogg, mp4, mpeg or wav).")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > voice.MAX_BYTES:
        raise HTTPException(413, "That recording is too long. Keep it under a minute.")
    audio = await voice.read_clip(request.stream())
    if not audio:
        raise HTTPException(422, "The recording was empty.")
    try:
        text = await voice.transcribe(audio, mime)
    except Exception:
        log.warning("transcription failed", exc_info=True)
        raise HTTPException(502, "Couldn't turn that into text. Please try again or type it.") from None
    if not text.strip():
        raise HTTPException(422, "Didn't catch that. Please try again.")
    return {"text": text.strip()}
