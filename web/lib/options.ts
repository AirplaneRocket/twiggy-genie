// Dish options Genie offers for open requests ("something sweet under 200"). Tapping one sends a message
// that names the dish, its price AND the restaurant, so the backend's which-restaurant check is satisfied and Genie
// adds exactly that dish. Dependency-free so `node --test` can load it.

export type DishOption = {
  dish_id: string; name: string; restaurant: string; price: number; eta_minutes: number | null;
  rating?: number | null; spice_level?: number | null; over_budget_by?: number | null;
};

function budgetNote(o: DishOption): string {
  if (typeof o.over_budget_by !== "number") return "";
  return o.over_budget_by > 0 ? `₹${o.over_budget_by.toLocaleString("en-IN")} over budget` : "Fits your budget";
}

const SPICE = ["not spicy", "mild", "a little spicy", "medium spicy", "spicy", "very spicy"];

// Rating and spice are what tell apart menu entries that share a name (the data has no descriptions).
function facts(o: DishOption): string {
  const out: string[] = [];
  if (typeof o.rating === "number") out.push(`★ ${o.rating.toFixed(1)}`);
  if (typeof o.spice_level === "number") out.push(SPICE[Math.max(0, Math.min(5, o.spice_level))]);
  return out.join(", ");
}

export function optionButton(o: DishOption): {
  title: string; price: string; detail: string; facts: string; budget: string; send: string;
} {
  const price = `₹${o.price.toLocaleString("en-IN")}`;
  return {
    title: o.name,
    price,
    detail: o.eta_minutes ? `${o.restaurant}, about ${o.eta_minutes} min` : o.restaurant,
    facts: facts(o),
    budget: budgetNote(o),
    // The price tells apart menu entries that share a name ("X (Regular)" at ₹272 and at ₹341).
    send: `Add ${o.name} for ${price} from ${o.restaurant}`,
  };
}
