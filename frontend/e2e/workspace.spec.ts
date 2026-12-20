import { test, expect } from "@playwright/test";
import { resolve } from "node:path";
test("run a real audit, inspect the matrix, download and reopen the result", async ({
  page,
}) => {
  await page.goto("/audit");
  await page
    .getByLabel("Research question")
    .fill("What are the application fee and submission deadline?");
  await page
    .getByLabel("Source passages")
    .fill(
      "The application fee is 15 euros.\n\nThe submission deadline is 12 June.",
    );
  await page.getByRole("button", { name: "Run evidence audit" }).click();
  await expect(
    page.getByRole("heading", { name: "Evidence release" }),
  ).toBeVisible({ timeout: 60000 });
  await page.getByRole("button", { name: "Coverage matrix" }).click();
  await page.locator(".matrixCell").first().click();
  await expect(
    page.getByRole("heading", { name: "Evidence inspector" }),
  ).toBeVisible();
  await page.locator(".reporthead").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: resolve("../docs/screenshots/evidence-reader.png"),
  });
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "PDF", exact: true }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
  await page.getByRole("link", { name: "Audit History", exact: true }).click();
  await page
    .getByRole("link", {
      name: "What are the application fee and submission deadline?",
    })
    .click();
  await expect(
    page.getByRole("heading", { name: "Session detail" }),
  ).toBeVisible();
});
test("create, index and inspect a knowledge base", async ({ page }) => {
  await page.goto("/library");
  await page.getByRole("button", { name: "Create collection" }).click();
  await page.getByLabel("Collection name").fill("Symposium documents");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page
    .getByRole("button", { name: "Add documents", exact: true })
    .first()
    .click();
  await page.locator("input[type=file]").setInputFiles([
    {
      name: "admissions.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("The application fee is 15 euros."),
    },
    {
      name: "calendar.md",
      mimeType: "text/markdown",
      buffer: Buffer.from("# Calendar\nThe submission deadline is 12 June."),
    },
  ]);
  await expect(page.getByText("Index operation result")).toBeVisible({
    timeout: 60000,
  });
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "admissions.txt", exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: resolve("../docs/screenshots/library.png") });
  await page
    .getByRole("button", { name: "admissions.txt", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Close inspector" }),
  ).toBeVisible();
  await page.goto("/retrieval");
  await page
    .getByLabel("Research question")
    .fill("What is the application fee?");
  await page
    .getByLabel("Knowledge base", { exact: true })
    .selectOption({ label: "Symposium documents" });
  await page.getByRole("button", { name: "Run retrieval" }).click();
  await page
    .getByRole("link", { name: "Audit ranked passages" })
    .click({ timeout: 60000 });
  await page.getByRole("button", { name: "Run evidence audit" }).click();
  await expect(
    page.getByRole("heading", { name: "Evidence release" }),
  ).toBeVisible({ timeout: 60000 });
});
test("inspect the recorded and live rollback timelines", async ({ page }) => {
  await page.goto("/correction?demo=academic-rollback");
  await expect(page.getByText("Recorded research trace")).toBeVisible();
  await page.getByRole("button", { name: "Run live demo" }).click();
  await expect(
    page.getByRole("button", { name: "View recorded trace" }),
  ).toBeVisible({ timeout: 60000 });
  await page
    .getByRole("heading", { name: "Measured stage durations" })
    .scrollIntoViewIfNeeded();
  await page.screenshot({ path: resolve("../docs/screenshots/timeline.png") });
  await page.getByRole("button", { name: "Conflicts", exact: true }).click();
  await expect(page.locator("blockquote").first()).toBeVisible();
});
test("every route renders at laptop and desktop sizes", async ({ page }) => {
  const failures: string[] = [];
  page.on("pageerror", (e) => failures.push(e.message));
  for (const width of [1440, 1920]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 1080 });
    for (const [url, title] of Object.entries({
      "/": "Workspace overview",
      "/library": "Knowledge bases",
      "/retrieval": "Retrieval playground",
      "/audit": "Evidence audit",
      "/correction": "Correction Studio",
      "/benchmarks": "Benchmark Lab",
      "/reports": "Reports centre",
      "/history": "Audit history",
      "/settings": "Workspace settings",
      "/models": "Model status",
    })) {
      await page.goto(url);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
      await expect(page.getByRole("alert")).toHaveCount(0);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page.getByText("4 of 4 local models available")).toBeVisible();
  await page.waitForTimeout(450);
  await page.screenshot({ path: resolve("../docs/screenshots/overview.png") });
  expect(failures).toEqual([]);
});
