/**
 * "Ask": a technician asks about a system and a fault; the answer comes from our records, links to them,
 * and takes feedback. Screenshots go to screens/assistant/.
 */
import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

const dir = "screens/assistant";

test("a technician asks how a pump unit works and why it won't start; the answer links to our records", async ({ page }) => {
  await signIn(page, "pt-mechanical");
  await page.getByRole("button", { name: "Ask about our equipment and faults" }).click();
  const panel = page.getByRole("dialog", { name: "Ask" });
  await panel.getByLabel("Your question").fill("How does line 4 pump A work, what are its parts, and why won't it start?");
  await panel.getByRole("button", { name: "Send" }).click();
  const answer = panel.getByRole("article", { name: "Answer" });
  await expect(answer).toContainText("Line 4 pump A unit");
  await expect(answer).toContainText("21B-VMS-401A");
  await expect(answer).toContainText("Didn't work");
  await answer.getByText(/From \d+ record/).click();
  await expect(answer.getByRole("link", { name: /Line 4 pump A unit/ })).toBeVisible();
  await answer.getByRole("button", { name: "Helpful", exact: true }).click();
  await expect(answer.getByRole("button", { name: "Helpful", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.screenshot({ path: `${dir}/1-ask-pump.png` });

  // A record link opens it.
  await answer.getByRole("link", { name: /Line 4 pump A unit/ }).click();
  await expect(page.getByRole("heading", { name: "Line 4 pump A unit" })).toBeVisible();
});

test("on a phone, Ask fits the header and opens full screen", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    baseURL: test.info().project.use.baseURL });
  const page = await context.newPage();
  await signIn(page, "operations");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.getByRole("button", { name: "Ask about our equipment and faults" }).click();
  const panel = page.getByRole("dialog", { name: "Ask" });
  await panel.getByRole("button", { name: /What usually stops line 4 pump A/ }).click();
  await expect(panel.getByRole("article", { name: "Answer" })).toBeVisible();
  await page.screenshot({ path: `${dir}/2-ask-phone.png` });
  await context.close();
});
