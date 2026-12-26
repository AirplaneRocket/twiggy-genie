"""Speech to text for Genie's mic button: one recorded clip in, a transcript out.

The transcript goes back to the browser and the user sends it as a normal chat message, so every Genie
guard still applies. Audio is neither stored nor logged.
"""

from google import genai
from google.genai import types

from app.config import get_settings

MAX_BYTES = 2 * 1024 * 1024  # about 60 s of opus audio
ALLOWED = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav"}

PROMPT = (
    "Transcribe this voice message from a food-ordering app user, word for word. They may speak English, "
    "Hindi or a mix (Hinglish); write Hindi words in Latin script as people type them (e.g. 'mujhe kuch "
    "meetha chahiye'). Write numbers as digits. Return only the transcript, with no quotes or commentary. "
    "If there is no speech, return nothing."
)

_client: genai.Client | None = None


def base_mime(content_type: str) -> str | None:
    """`audio/webm;codecs=opus` -> `audio/webm`; None if it isn't an audio type we accept."""
    mime = content_type.split(";", 1)[0].strip().lower()
    return mime if mime in ALLOWED else None


async def transcribe(audio: bytes, mime: str) -> str:
    global _client
    s = get_settings()
    if _client is None:
        _client = genai.Client(api_key=s.GEMINI_API_KEY or None)
    resp = await _client.aio.models.generate_content(
        model=s.MODEL_TEXT,
        contents=[types.Part.from_bytes(data=audio, mime_type=mime), PROMPT],
        config=types.GenerateContentConfig(temperature=0),
    )
    return (resp.text or "").strip()
