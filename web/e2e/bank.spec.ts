import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/**
 * Spec 07 in the browser: import data/seed/bank_sample.csv, see each case land where it should,
 * confirm a suggestion. It changes data, so it needs fresh demo invoices first:
 * `uv run python -m scripts.seed_demo_invoices --reset`, then E2E_BANK=1.
 */
test.skip(!process.env.E2E_BANK, "set E2E_BANK=1 after seed_demo_invoices --reset");

const SAMPLE = path.resolve(__dirname, "../../data/seed/bank_sample.csv");

test("approver imports a statement and confirms a suggested match", async ({ page }) => {
  await login(page, "approver");
  await page.goto("/bank");
  await page.getByTestId("bank-input").setInputFiles({
    name: `bank-sample-${Date.now()}.csv`,
    mimeType: "text/csv",
    buffer: readFileSync(SAMPLE),
  });
  await expect(page.getByText("6 lines imported; matching now")).toBeVisible();
  await expect(page.getByTestId("bank-processing")).toHaveCount(0, { timeout: 60_000 });

  await expect(page.getByRole("tab", { name: "Matched (1)" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Suggested (3)" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Unmatched (2)" })).toBeVisible();

  // The ambiguous payment shows both invoices; the person chooses.
  const ambiguous = page.getByRole("row", { name: /Invoice payment/ });
  await expect(ambiguous.getByRole("link", { name: "BNK-1007" })).toBeVisible();
  await expect(ambiguous.getByRole("link", { name: "BNK-1008" })).toBeVisible();

  const window = page.getByRole("row", { name: /Supplier payment/ });
  await window.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Match confirmed: the invoices are paid")).toBeVisible();
  await expect(page.getByRole("tab", { name: "Matched (2)" })).toBeVisible();

  await page.getByRole("tab", { name: "Unmatched (2)" }).click();
  await expect(page.getByRole("row", { name: /Payment BNK-1006/ })).toBeVisible(); // $3 off
  await expect(page.getByText(/Approved, unpaid after 10 days/)).toBeVisible();
});
