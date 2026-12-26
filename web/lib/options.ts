// Dish options Genie offers for open requests ("something sweet under 200"). Tapping one sends a message
// that names the dish, its price AND the restaurant, so the backend's which-restaurant check is satisfied and Genie
// adds exactly that dish. Dependency-free so `node --test` can load it.

export type DishOption = { dish_id: string; name: string; restaurant: string; price: number; eta_minutes: number | null };

export function optionButton(o: DishOption): { title: string; price: string; detail: string; send: string } {
  const price = `₹${o.price.toLocaleString("en-IN")}`;
  return {
    title: o.name,
    price,
    detail: o.eta_minutes ? `${o.restaurant}, about ${o.eta_minutes} min` : o.restaurant,
    // The price tells apart menu entries that share a name ("X (Regular)" at ₹272 and at ₹341).
    send: `Add ${o.name} for ${price} from ${o.restaurant}`,
  };
}
