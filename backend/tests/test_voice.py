import asyncio

import pytest
from fastapi import HTTPException

from app.agent import voice


@pytest.fixture
def heard(monkeypatch):
    calls = []

    async def fake(audio: bytes, mime: str) -> str:
        calls.append((audio, mime))
        return "mujhe biryani chahiye"

    monkeypatch.setattr(voice, "transcribe", fake)
    return calls


def post(client, token, body=b"\x1a\x45\xdf\xa3audio", ctype="audio/webm;codecs=opus"):
    headers = {"content-type": ctype}
    if token:
        headers["authorization"] = f"Bearer {token}"
    return client.post("/agent/transcribe", content=body, headers=headers)


def test_transcribe_requires_auth(client, heard):
    assert post(client, None).status_code == 401
    assert heard == []


def test_transcribe_returns_text(client, token_for, heard):
    r = post(client, token_for())
    assert r.status_code == 200 and r.json() == {"text": "mujhe biryani chahiye"}
    assert heard == [(b"\x1a\x45\xdf\xa3audio", "audio/webm")]


def test_transcribe_accepts_mp4(client, token_for, heard):
    assert post(client, token_for(), ctype="audio/mp4").status_code == 200
    assert heard[0][1] == "audio/mp4"


def test_transcribe_rejects_wrong_type(client, token_for, heard):
    assert post(client, token_for(), ctype="text/plain").status_code == 415
    assert heard == []


def test_transcribe_rejects_large(client, token_for, heard):
    assert post(client, token_for(), body=b"x" * (voice.MAX_BYTES + 1)).status_code == 413
    assert heard == []


def test_transcribe_rejects_empty_body(client, token_for, heard):
    assert post(client, token_for(), body=b"").status_code == 422


def test_transcribe_empty_transcript(client, token_for, monkeypatch):
    async def silent(audio, mime):
        return "  "

    monkeypatch.setattr(voice, "transcribe", silent)
    r = post(client, token_for())
    assert r.status_code == 422 and "catch" in r.json()["detail"]


def test_transcribe_model_failure(client, token_for, monkeypatch):
    async def broken(audio, mime):
        raise RuntimeError("model down")

    monkeypatch.setattr(voice, "transcribe", broken)
    assert post(client, token_for()).status_code == 502


def test_transcribe_rate_limited(client, token_for, heard, monkeypatch):
    from app.agent import ratelimit

    tok = token_for()
    monkeypatch.setattr(ratelimit.chat_user_limiter, "limit", 0)
    assert post(client, tok).status_code == 429
    assert heard == []


def test_base_mime():
    assert voice.base_mime("audio/webm;codecs=opus") == "audio/webm"
    assert voice.base_mime("AUDIO/MP4") == "audio/mp4"
    assert voice.base_mime("text/plain") is None
    assert voice.base_mime("") is None


def test_transcribe_rate_limit_checked_before_reading_upload(client, token_for, heard, monkeypatch):
    from app.agent import ratelimit

    tok = token_for()
    monkeypatch.setattr(ratelimit.chat_user_limiter, "limit", 0)
    assert post(client, tok, body=b"x" * (voice.MAX_BYTES + 1)).status_code == 429


async def _trickle(*chunks, pause=0.0):
    for c in chunks:
        await asyncio.sleep(pause)
        yield c


def test_read_clip_joins_chunks():
    assert asyncio.run(voice.read_clip(_trickle(b"ab", b"cd"), max_bytes=10, seconds=1)) == b"abcd"


def test_read_clip_rejects_too_large():
    with pytest.raises(HTTPException) as e:
        asyncio.run(voice.read_clip(_trickle(b"abc", b"def"), max_bytes=5, seconds=1))
    assert e.value.status_code == 413


def test_read_clip_times_out_on_slow_upload():
    with pytest.raises(HTTPException) as e:
        asyncio.run(voice.read_clip(_trickle(b"a", b"b", pause=0.2), max_bytes=10, seconds=0.1))
    assert e.value.status_code == 408
