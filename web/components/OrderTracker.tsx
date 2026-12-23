"use client";

import { useEffect, useState } from "react";
import { cancelOrder, Order, OrderStatus, rupees } from "@/lib/api";
import { watchOrder } from "@/lib/sse";

const STEPS: { status: OrderStatus; label: string }[] = [
  { status: "PLACED", label: "Placed" },
  { status: "ACCEPTED", label: "Restaurant accepted" },
  { status: "PREPARING", label: "Being prepared" },
  { status: "OUT_FOR_DELIVERY", label: "On the way" },
  { status: "DELIVERED", label: "Delivered" },
];

const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

export function OrderTracker({ orderId }: { orderId: number }) {
  const [order, setOrder] = useState<Order | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    let stopped = false;
    async function run() {
      // Reconnect with backoff until a terminal status arrives.
      for (let attempt = 0; !stopped && attempt < 6; attempt++) {
        try {
          await watchOrder(
            orderId,
            (e) => {
              if (e.event === "status") {
                setOrder(e.data as Order);
                setErr(null);
              } else if (e.event === "error") setErr("Tracking stopped. Sign in again to keep following this order.");
            },
            ctl.signal,
          );
          return;
        } catch {
          if (ctl.signal.aborted) return;
          setErr("Lost the live connection. Reconnecting…");
          await new Promise((r) => setTimeout(r, 1000 * 2 ** attempt));
        }
      }
    }
    run();
    return () => {
      stopped = true;
      ctl.abort();
    };
  }, [orderId]);

  async function onCancel() {
    setCancelling(true);
    try {
      setOrder(await cancelOrder(orderId));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Couldn't cancel the order.");
    } finally {
      setCancelling(false);
    }
  }

  if (!order) {
    return (
      <section className="rounded-md bg-paper px-5 py-4 text-sm text-ink-soft" aria-live="polite">
        Order #{orderId}: connecting…
      </section>
    );
  }

  const reached = new Map(order.timeline.map((t) => [t.status, t.at]));
  const cancelled = order.status === "CANCELLED";
  return (
    <section aria-labelledby={`order-${order.id}`} className="rounded-md bg-paper px-5 py-4" data-testid="tracker">
      <div className="flex items-baseline justify-between">
        <h2 id={`order-${order.id}`} className="font-display text-lg font-bold">
          Order #{order.id}
        </h2>
        <span className="text-sm tabular-nums">{rupees(order.total)}</span>
      </div>
      <p className="text-sm text-ink-soft">
        {order.restaurant_name}
        {!cancelled && order.status !== "DELIVERED" && <>, arriving by {time(order.estimated_delivery_at)}</>}
      </p>

      {cancelled ? (
        <p className="mt-3 rounded bg-chilli-soft px-3 py-2 text-sm text-chilli">This order was cancelled.</p>
      ) : (
        <ol className="mt-3 space-y-0" aria-live="polite">
          {STEPS.map((s, i) => {
            const at = reached.get(s.status);
            const current = order.status === s.status;
            return (
              <li key={s.status} className="relative flex gap-3 pb-3 last:pb-0">
                {i < STEPS.length - 1 && (
                  <span aria-hidden className={`absolute left-[7px] top-4 h-full w-0.5 ${at ? "bg-leaf" : "bg-steel-deep"}`} />
                )}
                <span
                  aria-hidden
                  className={`relative z-10 mt-0.5 h-4 w-4 shrink-0 rounded-full border-2 ${
                    at ? "border-leaf bg-leaf" : "border-steel-deep bg-paper"
                  } ${current && s.status !== "DELIVERED" ? "ring-4 ring-turmeric/40" : ""}`}
                />
                <span className={`flex-1 text-sm ${at ? "text-ink" : "text-ink-soft"} ${current ? "font-semibold" : ""}`}>
                  {s.label}
                </span>
                {at && <span className="text-xs tabular-nums text-ink-soft">{time(at)}</span>}
              </li>
            );
          })}
        </ol>
      )}

      {order.can_cancel && (
        <button
          type="button"
          onClick={onCancel}
          disabled={cancelling}
          className="mt-3 text-sm font-medium text-chilli underline-offset-2 hover:underline disabled:opacity-50"
        >
          {cancelling ? "Cancelling…" : "Cancel order"}
        </button>
      )}
      {err && <p className="mt-2 text-xs text-ink-soft">{err}</p>}
    </section>
  );
}
