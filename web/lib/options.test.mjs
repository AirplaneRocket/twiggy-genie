import { test } from "node:test";
import assert from "node:assert/strict";
import { optionButton } from "./options.ts";

test("an option button shows dish, price, place and time", () => {
  const b = optionButton({ dish_id: "D3", name: "Rasmalai (Large)", restaurant: "Desi Cafe 55", price: 126, eta_minutes: 54 });
  assert.equal(b.title, "Rasmalai (Large)");
  assert.equal(b.price, "₹126");
  assert.equal(b.detail, "Desi Cafe 55, about 54 min");
});

test("tapping it names the dish, price and restaurant, so Genie adds exactly that dish", () => {
  const b = optionButton({ dish_id: "D3", name: "Rasmalai (Large)", restaurant: "Desi Cafe 55", price: 1126, eta_minutes: 54 });
  assert.equal(b.send, "Add Rasmalai (Large) for ₹1,126 from Desi Cafe 55");
});

test("a missing ETA is left out rather than shown as a blank", () => {
  const b = optionButton({ dish_id: "D1", name: "Medu Vada", restaurant: "Sweet Corner 85", price: 1341, eta_minutes: null });
  assert.equal(b.detail, "Sweet Corner 85");
  assert.equal(b.price, "₹1,341");
});
