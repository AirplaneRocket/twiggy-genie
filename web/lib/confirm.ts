// Labels for the confirm buttons under a preview. The text each button sends must be a clean "yes" for the
// backend's confirmation gate (see backend/app/agent/lexicon.py and tests/test_lexicon.py).

export type Confirm = { stage: "first" | "second"; total: number; budget: number; requires_ack: string[] };

const rs = (n: number) => `₹${n.toLocaleString("en-IN")}`;

export function confirmButtons(c: Confirm): { primary: { label: string; send: string }; secondary: string } {
  if (c.stage === "second") {
    const over = c.requires_ack.includes("OVER_BUDGET") ? ` (over your ${rs(c.budget)} budget)` : "";
    return { primary: { label: `Yes, go ahead at ${rs(c.total)}${over}`, send: "Yes, go ahead" }, secondary: "Change something" };
  }
  return { primary: { label: `Place order for ${rs(c.total)}`, send: "Yes, place the order" }, secondary: "Change something" };
}
