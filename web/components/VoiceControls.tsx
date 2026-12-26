"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ApiError, transcribe } from "@/lib/api";
import { MAX_RECORDING_SECONDS, pickMimeType, speakableText } from "@/lib/voice";

type MicState = "idle" | "recording" | "working";

/** Tap to record, tap again to stop. The transcript goes into the message box; the user still presses Send. */
export function MicButton({
  disabled,
  onText,
  onError,
}: {
  disabled: boolean;
  onText: (text: string) => void;
  onError: (message: string | null) => void;
}) {
  const [state, setState] = useState<MicState>("idle");
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<number | null>(null);

  const stopTimer = () => {
    if (timer.current !== null) window.clearInterval(timer.current);
    timer.current = null;
  };
  useEffect(() => () => {
    stopTimer();
    recorder.current?.stream.getTracks().forEach((t) => t.stop());
  }, []);

  async function start() {
    onError(null);
    const type = typeof MediaRecorder === "undefined" ? null : pickMimeType((t) => MediaRecorder.isTypeSupported(t));
    if (!navigator.mediaDevices?.getUserMedia || !type) {
      onError("This browser can't record audio. You can still type.");
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onError("Microphone access is blocked. Allow it in the browser's site settings, or type instead.");
      return;
    }
    const chunks: Blob[] = [];
    const rec = new MediaRecorder(stream, { mimeType: type });
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = async () => {
      stopTimer();
      stream.getTracks().forEach((t) => t.stop());
      setState("working");
      try {
        onText(await transcribe(new Blob(chunks, { type: rec.mimeType || type })));
      } catch (err) {
        onError(err instanceof ApiError ? err.message : "Couldn't reach Genie. Please try again or type it.");
      } finally {
        setState("idle");
      }
    };
    recorder.current = rec;
    rec.start();
    setSeconds(0);
    setState("recording");
    timer.current = window.setInterval(() => {
      setSeconds((s) => {
        if (s + 1 >= MAX_RECORDING_SECONDS && rec.state === "recording") rec.stop();
        return s + 1;
      });
    }, 1000);
  }

  function stop() {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  const recording = state === "recording";
  const label = recording
    ? `Stop recording (${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")})`
    : state === "working"
      ? "Turning your voice into text"
      : "Speak your message";
  return (
    <button
      type="button"
      onClick={recording ? stop : start}
      disabled={(disabled && !recording) || state === "working"}
      aria-label={label}
      title={label}
      className={`flex h-11 min-w-11 items-center justify-center gap-1.5 rounded-xl border px-3 text-sm font-semibold disabled:opacity-40 ${
        recording ? "border-chilli bg-chilli text-paper" : "border-steel-deep bg-paper text-ink hover:border-ink"
      }`}
    >
      <MicIcon />
      {recording && <span aria-hidden className="w-8 tabular-nums">{`${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}</span>}
      {state === "working" && <span aria-hidden>…</span>}
    </button>
  );
}

function MicIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
    </svg>
  );
}

const SPEAK_KEY = "genie-speak";
const SPEAK_EVENT = "genie-speak-change";

function subscribeSpeak(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(SPEAK_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(SPEAK_EVENT, onChange);
  };
}
const noSubscribe = () => () => {};

/** Read Genie's replies aloud with the browser's voice. Off by default; the choice is remembered. */
export function useSpeaker() {
  const on = useSyncExternalStore(subscribeSpeak, () => window.localStorage.getItem(SPEAK_KEY) === "1", () => false);
  const supported = useSyncExternalStore(noSubscribe, () => "speechSynthesis" in window, () => false);
  const cancel = useCallback(() => {
    if (supported) window.speechSynthesis.cancel();
  }, [supported]);
  const toggle = useCallback(() => {
    window.localStorage.setItem(SPEAK_KEY, on ? "0" : "1");
    window.dispatchEvent(new Event(SPEAK_EVENT));
    if (on && supported) window.speechSynthesis.cancel();
  }, [on, supported]);
  const speak = useCallback(
    (markdown: string) => {
      const text = speakableText(markdown);
      if (!on || !supported || !text) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      const voices = window.speechSynthesis.getVoices();
      const indian = voices.find((v) => v.lang === "en-IN") ?? voices.find((v) => v.lang.startsWith("en"));
      if (indian) u.voice = indian;
      u.lang = indian?.lang ?? "en-IN";
      window.speechSynthesis.speak(u);
    },
    [on, supported],
  );
  return { on, supported, toggle, speak, cancel };
}
