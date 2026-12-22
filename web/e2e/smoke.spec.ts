import { expect, test } from "@playwright/test";

import { type DemoRole, login, tinyPdf } from "./helpers";

test("login, upload an invoice and view it", async ({ page }) => {
  await login(page, "clerk");
  await expect(page.getByRole("link", { name: "Approvals" })).toHaveCount(0); // not for clerks

  await page.goto("/upload");
  const run = Date.now().toString(36).toUpperCase();
  await page.getByTestId("upload-input").setInputFiles({
    name: `smoke-${run}.pdf`,
    mimeType: "application/pdf",
    buffer: tinyPdf(["Smoke Test Supplies", `INVOICE SMOKE-${run}`, "Total: 12.00 USD"]),
  });
  const open = page.getByRole("link", { name: "Open invoice" });
  await expect(open).toBeVisible();
  await open.click();

  await expect(page).toHaveURL(/\/invoices\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("tab", { name: "Fields" })).toBeVisible();
  await expect(page.getByTitle("Invoice file")).toBeVisible();
  await page.getByRole("tab", { name: "Audit trail" }).click();
  await expect(page.getByText("Invoice received")).toBeVisible();
});

test("a page needs a session", async ({ page }) => {
  await page.context().clearCookies();
  await page.goto("/invoices");
  await expect(page).toHaveURL(/\/login\?next=%2Finvoices$/);
});

// The sidebar shows each role only the pages the API lets it use (lib/roles.ts).
const LINKS: Record<DemoRole, string[]> = {
  clerk: ["Upload", "Invoices", "Exceptions", "Emails"],
  approver: ["Upload", "Invoices", "Exceptions", "Approvals", "Emails", "Bank"],
  manager: [
    "Dashboard",
    "Upload",
    "Invoices",
    "Exceptions",
    "Approvals",
    "Emails",
    "Bank",
    "Assistant",
    "Vendors",
  ],
  admin: ["Invoices", "Rules", "Users", "Agent runs"],
};

for (const [role, links] of Object.entries(LINKS) as [DemoRole, string[]][]) {
  test(`${role} sees only their links`, async ({ page }) => {
    await login(page, role);
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link")).toHaveText(links);
  });
}
