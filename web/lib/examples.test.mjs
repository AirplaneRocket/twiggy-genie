import { test } from "node:test";
import assert from "node:assert/strict";
import { examplesFor } from "./examples.ts";

const MEAT_EGG = /biryani|chicken|mutton|fish|prawn|egg/i;

test("jain and veg users never see meat, fish or egg suggestions", () => {
  for (const diet of ["jain", "veg"]) {
    for (const ex of examplesFor(diet, "Bengaluru")) assert.doesNotMatch(ex, MEAT_EGG, `${diet}: ${ex}`);
  }
});

test("eggetarian users see no meat or fish", () => {
  for (const ex of examplesFor("eggetarian", "Pune")) assert.doesNotMatch(ex, /biryani|chicken|mutton|fish|prawn/i);
});

test("jain examples say jain, so Genie keeps the diet in mind", () => {
  assert.ok(examplesFor("jain", "Pune").some((ex) => /jain/i.test(ex)));
});

test("examples name the user's city and keep one Hinglish prompt", () => {
  for (const diet of ["jain", "veg", "eggetarian", "nonveg"]) {
    const exs = examplesFor(diet, "Chennai");
    assert.equal(exs.length, 3);
    assert.ok(exs.some((ex) => ex.includes("Chennai")));
    assert.ok(exs.some((ex) => /chahiye/.test(ex)));
  }
});

test("unknown diet falls back to the strictest safe set", () => {
  assert.deepEqual(examplesFor("", "Pune"), examplesFor("jain", "Pune"));
});
