import { expect, test } from "@playwright/test";

test("login route preserves the browser-local demo mode", async ({ page }) => {
  await page.goto("/login");

  await expect(page.getByRole("heading", { name: "Demo mode" })).toBeVisible();
  await page.getByRole("link", { name: "Open demo workspace" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
});

test("dashboard loads with the demo workspace", async ({ page }) => {
  await page.goto("/");

  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: /Good morning, Alex/i })).toBeVisible();
  await expect(page.getByText("Demo workspace")).toBeVisible();
  await expect(page.getByRole("link", { name: "Start a research chat" })).toBeVisible();
});

test("primary navigation opens each workspace route", async ({ page }) => {
  await page.goto("/dashboard");
  const navigation = page.getByRole("navigation", { name: "Primary navigation" });

  for (const [label, path, heading] of [
    ["Documents", "/documents", "Documents"],
    ["AI chat", "/chat", "AI research"],
    ["History", "/history", "Conversation history"],
  ]) {
    await navigation.getByRole("link", { name: new RegExp(label) }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole("heading", { name: new RegExp(heading, "i") })).toBeVisible();
  }

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
});

test("document library shows seeded documents and supports search", async ({ page }) => {
  await page.goto("/documents");

  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
  await expect(page.getByText("Climate Adaptation in Coastal Cities.pdf")).toBeVisible();
  await expect(page.getByText("12 documents", { exact: true })).toBeVisible();

  await page.getByRole("textbox", { name: "Search documents" }).fill("Climate Adaptation");
  await expect(page.getByText("Climate Adaptation in Coastal Cities.pdf")).toBeVisible();
  await expect(page.getByText("Product Discovery Field Guide.pdf")).toHaveCount(0);
});

test("PDF upload interaction completes the mock processing flow", async ({ page }) => {
  await page.goto("/documents");
  await page.getByRole("button", { name: "Upload PDFs" }).click();

  const dialog = page.getByRole("dialog", { name: "Add documents" });
  await expect(dialog.getByText("Demo mode")).toBeVisible();
  await dialog.locator('input[type="file"]').setInputFiles({
    name: "playwright-upload.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\n% KnowFlow mock upload test\n%%EOF\n"),
  });
  await expect(dialog.getByText("playwright-upload.pdf")).toBeVisible();
  await dialog.getByRole("button", { name: "Add 1 document" }).click();

  await expect(dialog.getByRole("status")).toContainText("added to the demo queue");
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.getByText("playwright-upload.pdf")).toBeVisible();
  await expect(page.getByText("Indexed", { exact: true }).first()).toBeVisible();
});

test("chat submission creates a conversation visible in history", async ({ page }) => {
  await page.goto("/chat?docId=doc-climate");
  const question = "What are the main resilience strategies?";
  await page.getByRole("textbox", { name: "Your question" }).fill(question);
  await page.getByRole("button", { name: "Send question" }).click();

  await expect(page.getByRole("heading", { name: question, exact: true })).toBeVisible();
  await expect(page.getByText("No model was called.")).toBeVisible({ timeout: 10_000 });
  await expect(page).toHaveURL(/\/chat\/chat-/);

  await page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: "History" }).click();
  await expect(page.getByRole("heading", { name: "Conversation history" })).toBeVisible();
  const historyEntry = page.locator("article.history-item").filter({ hasText: question });
  await expect(historyEntry).toBeVisible();
  await expect(historyEntry).toContainText("2 messages");
  await historyEntry.locator("a.history-item-main").click();
  await expect(page.getByRole("heading", { name: question, exact: true })).toBeVisible();
});

test("settings changes can be saved in the browser demo", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await expect(page.getByText("gemini-embedding-001")).toBeVisible();
  await expect(page.getByText("Vector similarity")).toBeVisible();
  await expect(page.getByText("ChromaDB · cosine")).toBeVisible();
  await expect(page.getByText("ms-marco-MiniLM-L-6-v2")).toHaveCount(0);

  await page.getByLabel("Retrieval top-k").selectOption("15");
  await page.getByRole("button", { name: "Save changes" }).click();

  await expect(page.getByText("Saved in this browser")).toBeVisible();
  await expect(page.getByLabel("Retrieval top-k")).toHaveValue("15");
});
