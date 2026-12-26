import logging

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.agent import voice
from app.agent.genie import get_genie, sse
from app.agent.ratelimit import chat_global_limiter, chat_user_limiter
from app.auth.deps import bearer_token, current_user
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


@router.post("/transcribe")
async def transcribe(request: Request, user: User = Depends(current_user)):
    """Body: one recorded audio clip (Content-Type audio/webm, audio/mp4, ...). Returns {"text": transcript}."""
    mime = voice.base_mime(request.headers.get("content-type", ""))
    if mime is None:
        raise HTTPException(415, "Send the recording as audio (webm, ogg, mp4, mpeg or wav).")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > voice.MAX_BYTES:
        raise HTTPException(413, "That recording is too long. Keep it under a minute.")
    audio = bytearray()
    async for chunk in request.stream():
        audio += chunk
        if len(audio) > voice.MAX_BYTES:
            raise HTTPException(413, "That recording is too long. Keep it under a minute.")
    if not audio:
        raise HTTPException(422, "The recording was empty.")
    if not chat_user_limiter.allow(str(user.id)) or not chat_global_limiter.allow("all"):
        raise HTTPException(429, "Too many messages; please wait a minute.")
    try:
        text = await voice.transcribe(bytes(audio), mime)
    except Exception:
        log.warning("transcription failed", exc_info=True)
        raise HTTPException(502, "Couldn't turn that into text. Please try again or type it.") from None
    if not text.strip():
        raise HTTPException(422, "Didn't catch that. Please try again.")
    return {"text": text.strip()}
