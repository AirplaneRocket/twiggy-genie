"use client";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { Cart } from "@/lib/api";
import { SSEEvent, streamChat } from "@/lib/sse";
import { Markdown } from "@/lib/markdown";
import { Confirm, confirmButtons } from "@/lib/confirm";
import { examplesFor } from "@/lib/examples";
import { DishOption, optionButton } from "@/lib/options";
import { speakableOptions } from "@/lib/voice";
import { ToolCallRow, ToolSeg } from "./ToolCallRow";
import { MicButton, useSpeaker } from "./VoiceControls";

type TextSeg = { kind: "text"; text: string };
type Seg = TextSeg | ToolSeg;
type Msg = {
  role: "user" | "genie";
  segs: Seg[];
  pending?: boolean;
  error?: string;
  confirm?: Confirm;
  options?: DishOption[];
};

const SESSION_KEY = "twiggy_session";
const MSGS_KEY = "twiggy_msgs";

/** Apply one chat stream event to the Genie message being built. Pure, so it is easy to reason about. */
export function applyEvent(msg: Msg, e: SSEEvent): Msg {
  const d = (e.data ?? {}) as Record<string, unknown>;
  const segs = [...msg.segs];
  switch (e.event) {
    case "token": {
      const last = segs[segs.length - 1];
      if (last && last.kind === "text") segs[segs.length - 1] = { kind: "text", text: last.text + String(d.text ?? "") };
      else segs.push({ kind: "text", text: String(d.text ?? "") });
      return { ...msg, segs };
    }
    case "tool_call":
      segs.push({ kind: "tool", name: String(d.name), args: (d.args as Record<string, unknown>) ?? {} });
      return { ...msg, segs };
    case "tool_result": {
      for (let i = segs.length - 1; i >= 0; i--) {
        const s = segs[i];
        if (s.kind === "tool" && s.name === d.name && !s.result) {
          const held = Boolean((d.detail as { held?: boolean } | undefined)?.held);
          segs[i] = { ...s, result: { ok: Boolean(d.ok), summary: String(d.summary ?? ""), held } };
          break;
        }
      }
      return { ...msg, segs };
    }
    case "confirm":
      return { ...msg, confirm: d as unknown as Confirm };
    case "options":
      return { ...msg, options: (d.options as DishOption[]) ?? [] };
    case "error":
      return { ...msg, error: String(d.message ?? "Something went wrong.") };
    case "done":
      return { ...msg, pending: false };
    default:
      return msg;
  }
}

export function ChatPane({
  city,
  diet,
  onCart,
  onOrder,
}: {
  city: string;
  diet: string;
  onCart: (c: Cart) => void;
  onOrder: (id: number) => void;
}) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const sessionRef = useRef<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const speaker = useSpeaker();

  // Genie's session lives on the server; keep this tab's transcript alongside it so a refresh shows the same chat.
  useEffect(() => {
    sessionRef.current = window.sessionStorage.getItem(SESSION_KEY);
    try {
      const saved = JSON.parse(window.sessionStorage.getItem(MSGS_KEY) || "[]") as Msg[];
      if (saved.length) setMsgs(saved.map((m) => ({ ...m, pending: false })));
    } catch {
      /* ignore a corrupt transcript */
    }
  }, []);
  useEffect(() => {
    if (!busy) window.sessionStorage.setItem(MSGS_KEY, JSON.stringify(msgs.slice(-60)));
  }, [msgs, busy]);
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [msgs]);
  // Grow the message box with its text (up to max-h-40, then it scrolls), so a spoken message is fully visible.
  useEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight}px`;
  }, [input]);

  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setVoiceError(null);
    speaker.cancel();
    setBusy(true);
    let reply = "";
    let offered: DishOption[] = [];
    setMsgs((m) => [...m, { role: "user", segs: [{ kind: "text", text: message }] }, { role: "genie", segs: [], pending: true }]);
    const update = (fn: (m: Msg) => Msg) =>
      setMsgs((all) => {
        const next = [...all];
        next[next.length - 1] = fn(next[next.length - 1]);
        return next;
      });
    try {
      await streamChat(message, sessionRef.current, (e) => {
        const d = (e.data ?? {}) as Record<string, unknown>;
        if (e.event === "session" && typeof d.session_id === "string") {
          sessionRef.current = d.session_id;
          window.sessionStorage.setItem(SESSION_KEY, d.session_id);
        } else if (e.event === "cart" && d.cart) onCart(d.cart as Cart);
        else if (e.event === "order_placed" && typeof d.order_id === "number") onOrder(d.order_id);
        else if (e.event === "token") reply += String(d.text ?? "");
        else if (e.event === "options") offered = (d.options as DishOption[]) ?? [];
        update((m) => applyEvent(m, e));
      });
    } catch (err) {
      update((m) => ({ ...m, error: err instanceof Error ? err.message : "Couldn't reach Genie." }));
    } finally {
      update((m) => ({ ...m, pending: false }));
      setBusy(false);
      speaker.speak(`${reply} ${speakableOptions(offered)}`);
      inputRef.current?.focus();
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    send(input);
  }
  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(input);
    }
  }
  function newChat() {
    sessionRef.current = null;
    window.sessionStorage.removeItem(SESSION_KEY);
    window.sessionStorage.removeItem(MSGS_KEY);
    setMsgs([]);
  }

  const examples = examplesFor(diet, city);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-8" aria-live="polite">
        {msgs.length === 0 ? (
          <div className="mx-auto max-w-xl pt-10">
            <h1 className="font-display text-4xl leading-tight font-extrabold tracking-tight sm:text-5xl">
              What are you hungry for?
            </h1>
            <p className="mt-3 max-w-md text-ink-soft">
              Say it the way you&apos;d say it to a friend. Genie checks your diet, allergies and budget, shows you the order, and
              places it only when you say yes.
            </p>
            <ul className="mt-8 space-y-2">
              {examples.map((ex) => (
                <li key={ex}>
                  <button
                    type="button"
                    onClick={() => send(ex)}
                    className="rounded-full border border-steel-deep bg-paper px-4 py-2 text-left text-sm hover:border-ink"
                  >
                    {ex}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <div className="mx-auto max-w-2xl space-y-5">
            {msgs.map((m, i) =>
              m.role === "user" ? (
                <div key={i} className="flex justify-end">
                  <p className="max-w-[80%] rounded-2xl rounded-br-sm bg-ink px-4 py-2 whitespace-pre-wrap text-paper">
                    {(m.segs[0] as TextSeg).text}
                  </p>
                </div>
              ) : (
                <div key={i} className="max-w-[92%]" data-testid="genie-msg">
                  <p className="mb-1 font-display text-sm font-bold text-ink-soft">Genie</p>
                  {m.segs.map((s, j) =>
                    s.kind === "tool" ? (
                      <ToolCallRow key={j} seg={s} />
                    ) : (
                      <div key={j}>
                        <Markdown text={s.text} />
                      </div>
                    ),
                  )}
                  {m.pending && (
                    <p className="text-ink-soft">
                      <span className="caret" aria-label="Genie is replying" />
                    </p>
                  )}
                  {m.error && <p className="mt-2 rounded bg-chilli-soft px-3 py-2 text-sm text-chilli">{m.error}</p>}
                  {m.options && m.options.length > 0 && i === msgs.length - 1 && !busy && (
                    <OptionList options={m.options} onPick={send} />
                  )}
                  {m.confirm && i === msgs.length - 1 && !busy && (
                    <ConfirmBar
                      confirm={m.confirm}
                      onYes={send}
                      onChange={() => inputRef.current?.focus()}
                    />
                  )}
                </div>
              ),
            )}
            <div ref={endRef} />
          </div>
        )}
      </div>

      <form onSubmit={onSubmit} className="border-t border-steel-deep bg-steel px-4 py-3 sm:px-8">
        <div className="mx-auto flex max-w-2xl items-end gap-2">
          <label htmlFor="chat-input" className="sr-only">
            Message Genie
          </label>
          <textarea
            id="chat-input"
            ref={inputRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
            placeholder="Type what you'd like to eat"
            className="max-h-40 min-h-11 flex-1 resize-none rounded-xl border border-steel-deep bg-paper px-4 py-2.5 focus:border-ink focus:outline-none"
          />
          <MicButton
            disabled={busy}
            onStart={speaker.cancel}
            onError={setVoiceError}
            onText={(text) => {
              setInput((cur) => (cur.trim() ? `${cur.trim()} ${text}` : text));
              inputRef.current?.focus();
            }}
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            className="h-11 rounded-xl bg-turmeric px-5 font-semibold text-ink disabled:opacity-40"
          >
            Send
          </button>
        </div>
        {voiceError && (
          <p role="alert" className="mx-auto mt-1.5 max-w-2xl text-xs text-chilli">
            {voiceError}
          </p>
        )}
        <div className="mx-auto mt-1.5 flex max-w-2xl justify-end gap-4">
          {speaker.supported && (
            <button
              type="button"
              onClick={speaker.toggle}
              aria-pressed={speaker.on}
              className="text-xs text-ink-soft hover:text-ink"
            >
              {speaker.on ? "Read replies aloud: on" : "Read replies aloud: off"}
            </button>
          )}
          <button type="button" onClick={newChat} className="text-xs text-ink-soft hover:text-ink">
            Start a new chat
          </button>
        </div>
      </form>
    </div>
  );
}

function ConfirmBar({ confirm, onYes, onChange }: { confirm: Confirm; onYes: (text: string) => void; onChange: () => void }) {
  const b = confirmButtons(confirm);
  return (
    <div className="mt-3 flex flex-wrap gap-2" data-testid="confirm-bar">
      <button
        type="button"
        onClick={() => onYes(b.primary.send)}
        className="rounded-xl bg-leaf px-4 py-2 font-semibold text-paper hover:brightness-110"
      >
        {b.primary.label}
      </button>
      <button
        type="button"
        onClick={onChange}
        className="rounded-xl border border-steel-deep bg-paper px-4 py-2 text-ink hover:border-ink"
      >
        {b.secondary}
      </button>
    </div>
  );
}

function OptionList({ options, onPick }: { options: DishOption[]; onPick: (text: string) => void }) {
  return (
    <ul className="mt-3 grid max-w-md gap-2" aria-label="Choose a dish" data-testid="options">
      {options.map((o) => {
        const b = optionButton(o);
        return (
          <li key={o.dish_id}>
            <button
              type="button"
              onClick={() => onPick(b.send)}
              className="w-full rounded-xl border border-steel-deep bg-paper px-4 py-2.5 text-left hover:border-ink focus-visible:outline-2 focus-visible:outline-turmeric"
            >
              <span className="flex items-baseline justify-between gap-3">
                <span className="font-semibold">{b.title}</span>
                <span className="shrink-0 font-semibold tabular-nums">{b.price}</span>
              </span>
              <span className="flex items-baseline justify-between gap-3 text-sm text-ink-soft">
                <span>{b.detail}</span>
                {b.facts && <span className="shrink-0">{b.facts}</span>}
              </span>
              {b.budget && (
                <span className={`block text-sm ${o.over_budget_by ? "text-chilli" : "text-leaf"}`}>{b.budget}</span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
