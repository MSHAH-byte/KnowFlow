import { test } from "@playwright/test";

test.skip("API-mode browser coverage is reserved for a separately configured backend", async () => {
  // The current Playwright webServer explicitly starts the frontend in mock mode.
  // Add real API tests only when an isolated backend and data paths are configured.
});
