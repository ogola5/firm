/**
 * Parts and suppliers: a part asked for on the fault page, approved, ordered, delivered and fitted,
 * each by the right person; the scorecards; and help on every page.
 */
import { expect, test } from "@playwright/test";
import { apiGet, apiToken, menuLink, openFault, signIn, signOut, type Row } from "./helpers";

test("a part goes from the fault page to fitted, each step by the right person", async ({ page, request }) => {
  const token = await apiToken(request, "st-mechanical");
  const faults = await apiGet<{ items?: Row[] } | Row[]>(request, token, "/api/v1/faults?search=21B-P-401A");
  const rows = Array.isArray(faults) ? faults : (faults.items ?? []);
  const fault = rows.find((row) => !["CLOSED"].includes(String(row.status))) ?? rows[0];
  test.skip(!fault, "No fault on 21B-P-401A in this data");
  const item = `Coupling insert ${Date.now() % 100000}`;

  await signIn(page, "st-mechanical");
  await openFault(page, String(fault!.id));
  const parts = page.getByRole("region", { name: "Parts for this job" }).or(page.getByLabel("Parts for this job"));
  await parts.getByText("Ask for a replacement part").click();
  await parts.getByLabel("What is needed").fill(item);
  await parts.getByRole("button", { name: "Ask for it" }).click();
  await expect(parts.getByRole("article", { name: new RegExp(item) })).toContainText("Waiting for approval");
  await signOut(page);

  await signIn(page, "ct-mechanical");
  await page.goto("/supplies");
  const forChief = page.getByRole("article", { name: new RegExp(item) });
  await forChief.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(/Approved: procurement can order it/)).toBeVisible();
  await signOut(page);

  await signIn(page, "procurement");
  await expect(page.getByRole("heading", { name: "Parts and suppliers" })).toBeVisible();
  const order = page.getByRole("article", { name: new RegExp(item) });
  await order.getByLabel("Supplier", { exact: true }).selectOption({ label: "Coastline Engineering Supplies (illustrative)" });
  await order.getByRole("button", { name: "Record the order" }).click();
  await expect(order.getByRole("button", { name: "Delivered" })).toBeVisible();
  await order.getByRole("button", { name: "Delivered" }).click();
  await expect(page.getByText(/ready to fit/)).toBeVisible();
  await signOut(page);

  await signIn(page, "st-mechanical");
  await page.goto("/supplies");
  const fit = page.getByRole("article", { name: new RegExp(item) });
  await fit.getByRole("button", { name: "It is fitted" }).click();
  await expect(page.getByText(/Fitted. The clock/)).toBeVisible();
});

test("managers see where the days go and fair maker and supplier comparisons", async ({ page }) => {
  await signIn(page, "maintenance-manager");
  await (await menuLink(page, "Parts & suppliers")).click();
  await page.getByRole("button", { name: /Time to replace/ }).click();
  await expect(page.getByText(/From fault to the new part fitted/)).toBeVisible();
  await expect(page.getByRole("img", { name: /Median days at each step/ })).toBeVisible();
  await page.getByRole("button", { name: /^Makers/ }).click();
  await expect(page.getByText(/compared only with other makers of the same type/)).toBeVisible();
  await page.getByRole("button", { name: /Suppliers & contractors/ }).click();
  await expect(page.getByRole("region", { name: /Supplier Coastline/ }).or(page.getByLabel(/Supplier Coastline/))).toBeVisible();
});

test("every page has help for that page, and the menu is grouped", async ({ page }) => {
  await signIn(page, "st-electrical");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByText("Work", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Help for this page" }).click();
  await expect(page.getByRole("dialog", { name: /Help: Your home page/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await page.goto("/library");
  await page.getByRole("button", { name: "Help for this page" }).click();
  await expect(page.getByRole("dialog", { name: "Help: Library" })).toContainText("Pick the type of equipment");
});
