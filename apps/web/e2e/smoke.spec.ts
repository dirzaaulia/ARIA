import os from "node:os";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

async function blockingA11yViolations(page: Page) {
  const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return res.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

test("chat turn is answered and recorded as a mission", async ({ page, request }) => {
  const workspace = path.join(os.tmpdir(), "aria-e2e", "ws", "demo");
  const registered = await request.post("/api/workspaces", {
    data: { name: "demo", path: workspace },
  });
  expect(registered.ok()).toBeTruthy();

  const cspViolations: string[] = [];
  page.on("console", (msg) => {
    if (/content security policy/i.test(msg.text())) cspViolations.push(msg.text());
  });

  await page.goto("/");
  await expect(page.getByText("A.R.I.A.", { exact: true })).toBeVisible();
  expect(await blockingA11yViolations(page), "a11y: initial page").toEqual([]);

  // Hermetic: never route to a locally installed Antigravity CLI or a real provider.
  await page.getByTitle("Coding agent engine preference").selectOption("native");
  const composer = page.getByPlaceholder("Ask A.R.I.A. anything, or instruct an edit...");
  await composer.fill("Say ping");
  await composer.press("Enter");

  await expect(page.getByText("E2E-PONG from the local mock model.").first()).toBeVisible({
    timeout: 30_000,
  });
  const missions = await (await request.get("/api/missions")).json();
  expect(missions.map((m: { objective: string }) => m.objective)).toContain("Say ping");
  expect(await blockingA11yViolations(page), "a11y: conversation view").toEqual([]);
  expect(cspViolations).toEqual([]);
});
