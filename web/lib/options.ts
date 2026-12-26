// Dish options Genie offers for open requests ("something sweet under 200"). Tapping one sends a message
// that names the dish AND the restaurant, so the backend's which-restaurant check is satisfied and Genie
// adds exactly that dish. Dependency-free so `node --test` can load it.

export type DishOption = { dish_id: string; name: string; restaurant: string; price: number; eta_minutes: number | null };

export function optionButton(o: DishOption): { title: string; price: string; detail: string; send: string } {
  return {
    title: o.name,
    price: `₹${o.price.toLocaleString("en-IN")}`,
    detail: o.eta_minutes ? `${o.restaurant}, about ${o.eta_minutes} min` : o.restaurant,
    send: `Add ${o.name} from ${o.restaurant}`,
  };
}
