import { test } from "node:test";
import assert from "node:assert/strict";
import { pickMimeType, speakableOptions, speakableText } from "./voice.ts";
import { budgetShown } from "./budget.ts";

test("prefers webm opus when the browser can record it", () => {
  assert.equal(pickMimeType(() => true), "audio/webm;codecs=opus");
});

test("falls back to mp4 on Safari", () => {
  assert.equal(pickMimeType((t) => t === "audio/mp4"), "audio/mp4");
});

test("no supported type gives null", () => {
  assert.equal(pickMimeType(() => false), null);
});

test("markdown is read as plain words", () => {
  const md = "Here is your order:\n\n- **Item:** 1x Mysore Masala Dosa\n- **Total:** ₹272\n\nShall I place it?";
  assert.equal(speakableText(md), "Here is your order: Item: 1x Mysore Masala Dosa Total: rupees 272 Shall I place it?");
});

test("headings, code and underscores are dropped", () => {
  assert.equal(speakableText("## Done\n`order_id` _ready_ * now"), "Done order_id ready now");
});

test("options are read as a short numbered list", () => {
  const opts = [
    { name: "Mysore Masala Dosa (Regular)", price: 272, restaurant: "Sweet Corner 85" },
    { name: "Kadai Paneer", price: 1250, restaurant: "Tadka Cafe 73" },
  ];
  assert.equal(
    speakableOptions(opts),
    "Option 1: Mysore Masala Dosa (Regular), rupees 272, from Sweet Corner 85. Option 2: Kadai Paneer, rupees 1,250, from Tadka Cafe 73.",
  );
  assert.equal(speakableOptions([]), "");
});

test("budget box shows what was typed, or nothing when cleared", () => {
  assert.equal(budgetShown(null, 500), "500");
  assert.equal(budgetShown("", 0), "");
  assert.equal(budgetShown("100", 100), "100");
  // The profile loaded or changed elsewhere: show the real value.
  assert.equal(budgetShown("", 750), "750");
});
