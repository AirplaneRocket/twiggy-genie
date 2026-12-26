import { test } from "node:test";
import assert from "node:assert/strict";
import { confirmButtons } from "./confirm.ts";

test("first stage offers to place the order for the total", () => {
  const b = confirmButtons({ stage: "first", total: 682, budget: 500, requires_ack: ["OVER_BUDGET"] });
  assert.equal(b.primary.label, "Place order for ₹682");
  assert.equal(b.primary.send, "Yes, place the order");
  assert.equal(b.secondary, "Change something");
});

test("second stage names why it is asking again", () => {
  const over = confirmButtons({ stage: "second", total: 682, budget: 500, requires_ack: ["OVER_BUDGET"] });
  assert.equal(over.primary.label, "Yes, go ahead at ₹682 (over your ₹500 budget)");
  assert.equal(over.primary.send, "Yes, go ahead");
  const big = confirmButtons({ stage: "second", total: 2450, budget: 5000, requires_ack: ["HIGH_VALUE"] });
  assert.equal(big.primary.label, "Yes, go ahead at ₹2,450");
});
