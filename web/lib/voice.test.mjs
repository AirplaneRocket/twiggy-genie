import { test } from "node:test";
import assert from "node:assert/strict";
import { pickMimeType, speakableText } from "./voice.ts";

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
