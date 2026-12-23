"use client";

import { ALLERGEN_LABEL, Cart, DIETS, rupees } from "@/lib/api";
import { VegMark } from "./VegMark";

export function CartPanel({ cart, budget, flashKey }: { cart: Cart | null; budget: number | null; flashKey: number }) {
  const items = cart?.items ?? [];
  const diet = DIETS.find((d) => d.value === cart?.active_constraints.diet)?.label;
  const over = cart && budget !== null && cart.total > budget;
  return (
    <section aria-labelledby="cart-title" className="ticket rounded-t-md px-5 pt-4 pb-5" data-testid="cart">
      <div key={flashKey} className={flashKey ? "ticket-flash" : ""}>
        <div className="flex items-baseline justify-between">
          <h2 id="cart-title" className="font-display text-lg font-bold">
            Your order
          </h2>
          {cart?.eta_minutes ? <span className="text-sm text-ink-soft">about {cart.eta_minutes} min</span> : null}
        </div>
        {cart?.restaurant_name ? <p className="text-sm text-ink-soft">from {cart.restaurant_name}</p> : null}

        <div className="ticket-rule my-3" />

        {items.length === 0 ? (
          <p className="py-4 text-sm text-ink-soft">Nothing yet. Tell Genie what you feel like eating.</p>
        ) : (
          <ul className="space-y-2">
            {items.map((it) => (
              <li key={it.dish_id} className="flex items-start gap-2 text-[14px]">
                <span className="mt-1">
                  <VegMark vegType={it.veg_type} />
                </span>
                <span className="flex-1">
                  {it.name}
                  <span className="text-ink-soft"> × {it.qty}</span>
                </span>
                <span className="tabular-nums">{rupees(it.line_total)}</span>
              </li>
            ))}
          </ul>
        )}

        <div className="ticket-rule my-3" />

        <div className="flex items-baseline justify-between font-display text-xl font-bold tabular-nums">
          <span>Total</span>
          <span data-testid="cart-total">{rupees(cart?.total ?? 0)}</span>
        </div>
        {budget !== null && (
          <p className={`mt-1 text-sm ${over ? "font-medium text-chilli" : "text-ink-soft"}`}>
            {over ? `${rupees(cart!.total - budget)} over your ${rupees(budget)} budget` : `Budget ${rupees(budget)}`}
          </p>
        )}
        {cart && (
          <p className="mt-3 text-[13px] text-ink-soft">
            Checking for: {diet}
            {cart.active_constraints.allergens.length
              ? `, no ${cart.active_constraints.allergens.map((a) => ALLERGEN_LABEL[a] ?? a).join(", ").toLowerCase()}`
              : ""}
          </p>
        )}
      </div>
    </section>
  );
}
