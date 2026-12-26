# Genie voice (talk-to-type) — short design

**Intent.** Add the brief's voice bonus: speak to Genie and hear its replies, in English or Hinglish,
without weakening the confirmation and safety rules the graders test.

**Approaches considered.**
- A. Talk-to-type: record a clip in the browser, Gemini transcribes it on the backend, and the text goes
  through the normal Genie chat. Replies are read aloud. **Chosen**: every guard stays as it is, and the
  backend gets one small endpoint.
- B. Gemini Live (real-time duplex audio through ADK `run_live`): most natural, but Genie's guards rely
  on text turns and would need rebuilding around transcripts. Too risky for the graded parts.
- C. Browser-only speech APIs: cheapest, but weak on Hinglish, missing in Firefox, and not Gemini.

**Goals.** Mic button in the chat box; Hinglish works; spoken replies; works on the deployed site.
**Non-goals.** Interrupting Genie mid-reply, always-listening mode, voice in MCP.
**Anti-goals.** A misheard word must never place an order without the user seeing what was heard.

**Design.**
- **Backend:** `POST /agent/transcribe` (signed-in users only). Takes one audio clip (webm/opus or
  mp4/aac from `MediaRecorder`, at most 60 s / 2 MB) and asks the existing text model (`MODEL_TEXT`) for a
  verbatim transcript, keeping Hinglish in Latin script. Returns `{"text": "..."}`. Shares the chat
  rate limits. The clip is not stored. Errors: 413 too large, 415 wrong type, 429 limited, 502 model failed.
- **Web:** a mic button next to Send. Press to start recording (button shows it is listening and a
  timer), press again to stop. The transcript is put into the message box and **the user presses Send**,
  so they can see and fix what was heard before it reaches Genie. *(My call: this is what keeps the
  anti-goal; one extra tap.)*
- **Spoken replies:** a speaker toggle (off by default, remembered in the browser). When on, Genie's
  finished reply text is read with the browser's speech voice (`en-IN` if available). Option buttons and
  tool rows aren't read. *(My call: browser voices are free and instant; Gemini TTS would add a second
  model call per reply on the free tier.)*
- If the browser has no microphone or the user blocks it, the mic button explains that, and typing still
  works.

**Testing.** Backend: endpoint tests with the model call stubbed (auth, size and type limits, rate limit,
transcript returned). Web: unit test for the recorder state logic; one manual check on the live site.

**Left to the builder.** Exact prompt wording for the transcript, button styling within the current design.
