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

test("rating and spice are shown, so two dishes with one name can be told apart", () => {
  const b = optionButton({ dish_id: "T1", name: "Schezwan Fried Rice (Regular)", restaurant: "Dragon Hub 67", price: 341,
    eta_minutes: 38, rating: 4.4, spice_level: 5 });
  assert.equal(b.detail, "Dragon Hub 67, about 38 min");
  assert.equal(b.facts, "★ 4.4, very spicy");
  const mild = optionButton({ dish_id: "T2", name: "Curd Rice", restaurant: "X", price: 99, eta_minutes: null, rating: 3.6, spice_level: 1 });
  assert.equal(mild.facts, "★ 3.6, mild");
  const none = optionButton({ dish_id: "T3", name: "Idli", restaurant: "X", price: 99, eta_minutes: null });
  assert.equal(none.facts, "");
});

test("each option says whether it fits the budget", () => {
  const base = { dish_id: "A", name: "Idli", restaurant: "X", price: 99, eta_minutes: null };
  assert.equal(optionButton({ ...base, over_budget_by: 0 }).budget, "Fits your budget");
  assert.equal(optionButton({ ...base, over_budget_by: 1129 }).budget, "₹1,129 over budget");
  assert.equal(optionButton(base).budget, "");
});
