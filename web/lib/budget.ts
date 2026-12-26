/**
 * What the budget box shows. `draft` is what the user typed (null before they type). A number input bound
 * straight to a number turns "" into 0, so clearing the box and typing 100 gave "0100".
 */
export function budgetShown(draft: string | null, budget: number): string {
  if (draft !== null && Number(draft || 0) === budget) return draft;
  return String(budget);
}
