# Genie Voice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Talk-to-type voice for Genie: record a clip, Gemini transcribes it, the user sends it; replies can be read aloud.

**Architecture:** One new backend endpoint takes the raw audio body and asks `MODEL_TEXT` for a transcript.
The web app records with `MediaRecorder`, puts the transcript in the message box, and reads finished replies with
`speechSynthesis` when the speaker toggle is on. Genie's chat path is unchanged.

**Tech Stack:** FastAPI, google-genai (already a dependency via ADK), Next.js 16 / React 19, node:test.

**Spec:** docs/superpowers/specs/2026-12-27-genie-voice-design.md

## Global Constraints
- Clip limit: 2 MB body (about 60 s of opus). Allowed types: `audio/webm`, `audio/ogg`, `audio/mp4`, `audio/mpeg`, `audio/wav` (parameters like `;codecs=opus` ignored).
- Errors: 401 not signed in, 413 too large, 415 wrong type, 422 empty, 429 rate limited, 502 model failed.
- Shares `chat_user_limiter` / `chat_global_limiter`. Audio is never stored or logged.
- The transcript is never sent automatically; the user presses Send.
- Speaker toggle off by default, stored in `localStorage` key `genie-speak`.
- No new Python or npm dependencies (raw request body, not multipart).

## Review Focus
- Browser without `MediaRecorder` or with mic permission denied: button explains, typing still works (manual check, Task 3).
- Model returns an empty transcript (silence): 422-style friendly message, box unchanged (`test_transcribe_empty_transcript`).
- Safari records `audio/mp4`: accepted (`test_transcribe_accepts_mp4`).
- Markdown in replies (`**bold**`, bullets, ₹) read aloud cleanly (`speakableText` tests).
- Long-running speech when a new reply starts or the user sends: previous speech cancelled (Task 3).

---

### Task 1: Backend transcribe endpoint

**Files:** Create `backend/app/agent/voice.py`; modify `backend/app/agent/routes.py`; test `backend/tests/test_voice.py`.

**Interfaces — Produces:** `POST /agent/transcribe` (body = audio bytes, `Content-Type` = audio type) → `{"text": str}`;
`voice.transcribe(audio: bytes, mime: str) -> str`; `voice.base_mime(content_type: str) -> str | None`.

- [ ] Step 1: tests (model stubbed with `monkeypatch.setattr(voice, "transcribe", ...)`):
  `test_transcribe_requires_auth` (401), `test_transcribe_returns_text` (200, `{"text": "mujhe biryani chahiye"}`, stub got the bytes and `audio/webm`),
  `test_transcribe_accepts_mp4`, `test_transcribe_rejects_wrong_type` (`text/plain` → 415), `test_transcribe_rejects_large` (2 MB + 1 → 413),
  `test_transcribe_rejects_empty_body` (422), `test_transcribe_empty_transcript` (stub returns "  " → 422),
  `test_transcribe_model_failure` (stub raises → 502), `test_transcribe_rate_limited` (limiter limit 0 → 429).
- [ ] Step 2: run, expect FAIL (404 / import error).
- [ ] Step 3: implement. `transcribe` uses `google.genai.Client(api_key=settings.GEMINI_API_KEY).aio.models.generate_content` (async) with
  `types.Part.from_bytes(data=audio, mime_type=mime)` and a prompt: verbatim transcript, Hindi/Hinglish in Latin script, no commentary, empty if no speech.
- [ ] Step 4: `uv run pytest -q` all pass. Commit.

### Task 2: Web voice helpers

**Files:** Create `web/lib/voice.ts`; test `web/lib/voice.test.mjs`.

**Interfaces — Produces:** `pickMimeType(isSupported: (t: string) => boolean): string | null` (prefers `audio/webm;codecs=opus`, then `audio/webm`, `audio/mp4`, `audio/ogg`);
`speakableText(markdown: string): string` (drops `**`, `_`, backticks, list bullets, headings; `₹` → "rupees "; collapses whitespace);
`transcribe(blob: Blob): Promise<string>` (POST raw blob with its type, bearer token, via the shared `API_URL`).

- [ ] Step 1: tests for `pickMimeType` (webm first, mp4 fallback, none → null) and `speakableText` (bold, bullets, ₹272 → "rupees 272").
- [ ] Step 2: run `npm test`, expect FAIL. Step 3: implement. Step 4: `npm test`, `npx tsc --noEmit`, `npm run lint` pass. Commit.

### Task 3: Mic button and speaker toggle in the chat

**Files:** Create `web/components/VoiceControls.tsx`; modify `web/components/ChatPane.tsx`.

**Interfaces — Consumes:** Task 2 helpers.

- [ ] Mic button left of Send: idle → recording (shows "Listening 0:07", stops itself at 60 s) → transcribing (disabled) → text appended to the input and the input focused. Errors shown in one line under the box: no mic support, permission denied, "Didn't catch that", rate limit.
- [ ] Speaker toggle next to "Start a new chat" (`aria-pressed`). When on, on the `done` event speak `speakableText` of the reply's text segments with `lang` `en-IN`; cancel any speech when a message is sent.
- [ ] `npm test`, `npx tsc --noEmit`, `npm run lint`, Playwright smoke pass. Manual check in the local browser. Commit.

### Task 4: Ship

- [ ] README "Genie" section + "Not built" list, ARCHITECTURE streaming section: mention voice. Push (Render rebuilds the backend; `vercel deploy --prod` the web). Live check: record a clip on the deployed site.
