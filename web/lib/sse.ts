import { API_URL, getToken } from "./api";

export type SSEEvent = { event: string; data: unknown };

/** Parse one text/event-stream frame ("event: x\ndata: {...}"). Returns null for comments/empty frames. */
export function parseFrame(frame: string): SSEEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const raw of frame.split(/\r?\n/)) {
    if (!raw || raw.startsWith(":")) continue;
    const i = raw.indexOf(":");
    const field = i === -1 ? raw : raw.slice(0, i);
    const value = i === -1 ? "" : raw.slice(i + 1).replace(/^ /, "");
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  if (!data.length) return null;
  const text = data.join("\n");
  try {
    return { event, data: JSON.parse(text) };
  } catch {
    return { event, data: text };
  }
}

/**
 * Read a text/event-stream with fetch, so the bearer goes in the Authorization header
 * (EventSource can't set headers, and tokens never go in the URL).
 */
export async function readSSE(path: string, init: RequestInit, onEvent: (e: SSEEvent) => void): Promise<void> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  headers.set("Accept", "text/event-stream");
  const res = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (!res.ok || !res.body) {
    const body = await res.json().catch(() => null);
    const msg = (body && (body.detail || body.message)) || `Request failed (${res.status})`;
    throw new Error(typeof msg === "string" ? msg : `Request failed (${res.status})`);
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let cut: number;
    while ((cut = buf.search(/\r?\n\r?\n/)) !== -1) {
      const frame = buf.slice(0, cut);
      buf = buf.slice(cut).replace(/^\r?\n\r?\n/, "");
      const ev = parseFrame(frame);
      if (ev) onEvent(ev);
    }
  }
  const tail = parseFrame(buf);
  if (tail) onEvent(tail);
}

export function streamChat(message: string, sessionId: string | null, onEvent: (e: SSEEvent) => void, signal?: AbortSignal) {
  return readSSE(
    "/agent/chat",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, session_id: sessionId }),
      signal,
    },
    onEvent,
  );
}

export function watchOrder(orderId: number, onEvent: (e: SSEEvent) => void, signal?: AbortSignal) {
  return readSSE(`/api/orders/${orderId}/events`, { method: "GET", signal }, onEvent);
}
