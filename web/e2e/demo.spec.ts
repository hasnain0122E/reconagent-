import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/**
 * The full spec 06 demo with real AI models. It needs two fresh invoices made by
 * `uv run python scripts/make_demo_invoices.py <dir>` and E2E_DEMO_DIR=<dir>.
 */
const DIR = process.env.E2E_DEMO_DIR;
test.skip(!DIR, "set E2E_DEMO_DIR to run the demo");
// Real models on a rate-limited Groq account: a run takes several minutes.
test.setTimeout(25 * 60_000);

type Demo = { clean: { file: string; number: string }; bad: { file: string; number: string } };

test("clerk uploads, disputes; approver sends and approves; manager exports", async ({ page }) => {
  const demo = JSON.parse(readFileSync(path.join(DIR!, "demo.json"), "utf-8")) as Demo;

  // 1. The clerk uploads a clean and a bad invoice.
  await login(page, "clerk");
  if (!process.env.E2E_DEMO_UPLOADED) {
    // E2E_DEMO_UPLOADED=1 continues a run whose two invoices were already uploaded.
    await page.goto("/upload");
    await page.getByTestId("upload-input").setInputFiles([demo.clean.file, demo.bad.file]);
    // Each row ends with "Now: <status or step>" once the invoice waits for a person.
    await expect(page.getByTestId("upload-state").filter({ hasText: /^Now:/ })).toHaveCount(2, {
      timeout: 12 * 60_000,
    });
  }

  // 2. The bad one is in the exception queue with an AI explanation; the clerk disputes it.
  await page.goto("/exceptions");
  const card = page.locator("li", { hasText: demo.bad.number });
  await expect(card.getByText("Price variance").first()).toBeVisible({ timeout: 90_000 });
  await expect(card.getByText("AI", { exact: true }).first()).toBeVisible();
  await expect(card.getByRole("button", { name: "Accept" })).toBeDisabled(); // managers only
  await card.getByRole("button", { name: "Dispute with vendor" }).click();
  await expect(page.getByText("Dispute started")).toBeVisible();

  // 3. The approver reviews the AI draft and sends it.
  await login(page, "approver");
  await page.goto("/emails");
  const draft = page.getByRole("button", { name: new RegExp(demo.bad.number) }).first();
  await expect(async () => {
    await page.reload();
    await expect(draft).toBeVisible({ timeout: 5_000 });
  }).toPass({ timeout: 8 * 60_000 });
  await draft.click();
  await page.getByRole("button", { name: "Approve and send" }).click();
  await expect(page.getByText("Approved: the email is being sent")).toBeVisible();
  await page.getByRole("link", { name: "Open invoice", exact: true }).click();
  await expect(page.locator("[data-status]").first()).toHaveAttribute("data-status", "DISPUTED", {
    timeout: 3 * 60_000,
  });

  // 4. The approver approves the clean invoice, with the amount on the button.
  await page.goto("/approvals");
  const row = page.getByRole("row", { name: new RegExp(demo.clean.number) });
  await row.getByRole("button", { name: /^Approve \$/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^Approve \$/ }).click();
  await expect(page.getByText("Approval recorded")).toBeVisible();

  // 5. The manager downloads the payment CSV, which lists the approved invoice.
  await login(page, "manager");
  await page.goto("/approvals");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Payment CSV" }).click();
  const csv = readFileSync(await (await download).path(), "utf-8");
  expect(csv).toContain(demo.clean.number);
});
