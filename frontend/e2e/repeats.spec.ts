/**
 * Repeat faults, as people meet them: the reporter recognises the Tank 601 inlet valve fault from six days ago
 * in their own words, and the technician opens the new job to "Last time": cause, what worked, what did not,
 * who fixed it. Uses the illustrative history in backend/app/seed_repeat_story.py. Screenshots go to screens/repeats/.
 */
import { expect, test } from "@playwright/test";
import { apiGet, apiPost, apiToken, signIn, type Row } from "./helpers";

const dir = "screens/repeats";

test("the reporter recognises an earlier fault from their own words", async ({ page }) => {
  await signIn(page, "operations");
  await page.goto("/report");
  await page.getByLabel("1. Which equipment?").fill("valve feeding 601");
  const same = page.getByRole("region", { name: /Is it the same as/ });
  await expect(same).toBeVisible({ timeout: 10_000 });
  await expect(same.getByText("11A-MOV-601").first()).toBeVisible();
  await page.screenshot({ path: `${dir}/1-is-it-the-same.png`, fullPage: true });

  await same.getByRole("button", { name: /Yes, same as KPC-/ }).first().click();
  await expect(page.getByText(/^Same as KPC-/)).toBeVisible();
  await expect(page.getByText("Confirmed", { exact: true })).toBeVisible();
  await page.screenshot({ path: `${dir}/2-same-one.png`, fullPage: true });
});

test("the job opens on what happened last time", async ({ page, request }) => {
  const operations = await apiToken(request, "operations");
  const valve = (await apiGet<Row[]>(request, operations, "/api/v1/equipment?search=11A-MOV-601")).find((row) => row.tag === "11A-MOV-601")!;
  const fault = await apiPost<{ id: string; repeat?: { is_repeat: boolean; headline: string } }>(request, operations, "/api/v1/faults", {
    equipment_id: valve.id, equipment_confirmed: true, symptom: "Won't open / close",
    description: "The valve feeding 601 won't open again", operational_impact: "Stopped: Operation stopped or at risk",
    typed_equipment_text: "valve feeding 601",
  });
  expect(fault.repeat?.is_repeat).toBe(true);

  await signIn(page, "automation");
  await page.goto(`/faults?mode=history&fault=${fault.id}`);
  const card = page.getByRole("region", { name: fault.repeat!.headline });
  await expect(card).toBeVisible();
  await expect(card.getByRole("heading", { name: "Last time" })).toBeVisible();
  await expect(card.getByRole("heading", { name: "What worked" })).toBeVisible();
  await expect(card.getByText(/greased the stem/)).toBeVisible();
  await expect(card.getByRole("heading", { name: /What did not work/ })).toBeVisible();
  await expect(card.getByText(/Fixed by/)).toBeVisible();
  await page.screenshot({ path: `${dir}/3-last-time.png`, fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(card).toBeVisible();
  await page.screenshot({ path: `${dir}/4-last-time-phone.png`, fullPage: true });
});
