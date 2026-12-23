"use client";

import { useState } from "react";

export type ToolSeg = {
  kind: "tool";
  name: string;
  args: Record<string, unknown>;
  result?: { ok: boolean; summary: string };
};

const LABEL: Record<string, string> = {
  get_profile: "Checked your profile",
  set_session_constraints: "Set constraints for this chat",
  search_restaurants: "Searched restaurants",
  get_menu: "Opened a menu",
  add_to_cart: "Added to cart",
  update_cart_item: "Changed the cart",
  view_cart: "Looked at the cart",
  preview_order: "Prepared the order preview",
  place_order: "Placed the order",
  track_order: "Checked the order",
  cancel_order: "Cancelled the order",
  list_orders: "Looked at past orders",
};

function argLine(args: Record<string, unknown>): string {
  return Object.entries(args)
    .filter(([, v]) => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(", ");
}

export function ToolCallRow({ seg }: { seg: ToolSeg }) {
  const [open, setOpen] = useState(false);
  const blocked = seg.result && !seg.result.ok;
  const running = !seg.result;
  const line = argLine(seg.args);
  return (
    <div
      className={`my-1.5 rounded-md border text-[13px] ${
        blocked ? "border-chilli/40 bg-chilli-soft" : "border-steel-deep bg-white/60"
      }`}
      data-testid="tool-row"
    >
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left"
      >
        <span
          aria-hidden
          className={`inline-block h-2 w-2 shrink-0 rounded-full ${
            running ? "animate-pulse bg-turmeric" : blocked ? "bg-chilli" : "bg-leaf"
          }`}
        />
        <span className="font-medium">{LABEL[seg.name] ?? seg.name}</span>
        <span className="min-w-0 flex-1 truncate text-ink-soft">
          {seg.result ? seg.result.summary : "working…"}
        </span>
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden className={`shrink-0 transition-transform ${open ? "rotate-90" : ""}`}>
          <path d="M3 1.5 L7 5 L3 8.5" stroke="currentColor" fill="none" strokeWidth="1.5" />
        </svg>
      </button>
      {open && (
        <div className="border-t border-steel-deep/70 px-2.5 py-2 font-mono text-[12px] leading-relaxed text-ink-soft">
          <div>
            <span className="text-ink">{seg.name}</span>({line})
          </div>
          {seg.result && <div className={blocked ? "text-chilli" : ""}>{seg.result.summary}</div>}
        </div>
      )}
    </div>
  );
}
