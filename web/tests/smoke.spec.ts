import { expect, test } from "@playwright/test";

test("sign up, message Genie, see a tool call and a reply", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Email").fill(`smoke-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("smoke-pass-123");
  await page.getByLabel("Delivery address").fill("1 Test Street");
  await page.getByText("Peanut", { exact: true }).click();
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page.getByRole("heading", { name: "What are you hungry for?" })).toBeVisible();
  await page.getByLabel("Message Genie").fill("order something spicy under 300 that arrives in 30 minutes, I am vegetarian");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByTestId("tool-row").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByLabel("Genie is replying")).toHaveCount(0, { timeout: 60_000 });
  await expect(page.getByTestId("genie-msg").last()).not.toBeEmpty();
});
