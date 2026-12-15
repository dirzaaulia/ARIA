import os from "node:os";
import path from "node:path";
import { expect, test } from "@playwright/test";

test("chat turn is answered and recorded as a mission", async ({ page, request }) => {
  const workspace = path.join(os.tmpdir(), "aria-e2e", "ws", "demo");
  const registered = await request.post("/api/workspaces", {
    data: { name: "demo", path: workspace },
  });
  expect(registered.ok()).toBeTruthy();

  await page.goto("/");
  await expect(page.getByText("A.R.I.A.", { exact: true })).toBeVisible();

  const composer = page.getByPlaceholder("Ask A.R.I.A. anything, or instruct an edit...");
  await composer.fill("Say ping");
  await composer.press("Enter");

  await expect(page.getByText("E2E-PONG from the local mock model.").first()).toBeVisible({
    timeout: 30_000,
  });
  const missions = await (await request.get("/api/missions")).json();
  expect(missions.map((m: { objective: string }) => m.objective)).toContain("Say ping");
});
