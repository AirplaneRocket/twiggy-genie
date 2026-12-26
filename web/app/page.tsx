"use client";

import { useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { CartPanel } from "@/components/CartPanel";
import { ChatPane } from "@/components/ChatPane";
import { OrderTracker } from "@/components/OrderTracker";
import { Cart, getCart, listOrders, rupees } from "@/lib/api";
import { OfflineNotice, useUser } from "@/lib/useUser";

const ACTIVE = new Set(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"]);

export default function ChatPage() {
  const { user, offline, retry } = useUser();
  const [cart, setCart] = useState<Cart | null>(null);
  const [flash, setFlash] = useState(0);
  const [orderIds, setOrderIds] = useState<number[]>([]);
  const [sideOpen, setSideOpen] = useState(false);

  useEffect(() => {
    if (!user) return;
    getCart().then(setCart).catch(() => {});
    listOrders()
      .then((os) => setOrderIds(os.filter((o) => ACTIVE.has(o.status)).map((o) => o.id).slice(0, 3)))
      .catch(() => {});
  }, [user]);

  function onCart(c: Cart) {
    setCart(c);
    setFlash((n) => n + 1);
  }
  function onOrder(id: number) {
    setOrderIds((ids) => [id, ...ids.filter((x) => x !== id)].slice(0, 3));
    getCart().then(setCart).catch(() => {});
  }

  if (offline) return <OfflineNotice onRetry={retry} />;
  if (!user) {
    return <div className="flex min-h-screen items-center justify-center text-ink-soft">Loading…</div>;
  }

  return (
    <div className="flex h-dvh flex-col">
      <AppHeader email={user.email} />
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <main className="flex min-h-0 flex-1 flex-col">
          <ChatPane city={user.profile.city} diet={user.profile.diet} onCart={onCart} onOrder={onOrder} />
        </main>
        <aside aria-label="Cart and orders" className="shrink-0 border-t border-steel-deep bg-steel-deep/40 lg:w-[360px] lg:border-t-0 lg:border-l">
          <button
            type="button"
            onClick={() => setSideOpen((o) => !o)}
            aria-expanded={sideOpen}
            className="flex w-full items-center justify-between px-4 py-2.5 text-sm font-medium lg:hidden"
          >
            <span>
              {cart && cart.items.length
                ? `Your order: ${cart.items.reduce((n, i) => n + i.qty, 0)} item${cart.items.reduce((n, i) => n + i.qty, 0) === 1 ? "" : "s"}, ${rupees(cart.total)}`
                : "Your order is empty"}
              {orderIds.length ? `, ${orderIds.length} on the way` : ""}
            </span>
            <span className="text-ink-soft">{sideOpen ? "Hide" : "Show"}</span>
          </button>
          <div className={`${sideOpen ? "block" : "hidden"} max-h-[60vh] space-y-6 overflow-y-auto p-4 pt-0 lg:block lg:max-h-none lg:h-full lg:pt-4`}>
            <CartPanel cart={cart} budget={user.profile.budget} flashKey={flash} />
            {orderIds.map((id) => (
              <OrderTracker key={id} orderId={id} />
            ))}
          </div>
        </aside>
      </div>
    </div>
  );
}
