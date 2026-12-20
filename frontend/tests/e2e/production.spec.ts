import { randomBytes, randomUUID } from "node:crypto";
import {
  expect,
  test,
  type BrowserContext,
  type Page,
} from "@playwright/test";

const BACKEND_ORIGIN = "https://knowflow-backend-dn7i.onrender.com";
const SESSION_COOKIE = "knowflow_session";
const LOGIN_RESPONSE_TIMEOUT_MS = 30_000;

type E2EEnvironment = {
  baseURL: string;
  email: string;
  password: string;
};

function getE2EEnvironment(): E2EEnvironment {
  const { E2E_BASE_URL, E2E_OWNER_EMAIL, E2E_OWNER_PASSWORD } = process.env;

  if (!E2E_BASE_URL || !E2E_OWNER_EMAIL || !E2E_OWNER_PASSWORD) {
    throw new Error(
      "Set E2E_BASE_URL, E2E_OWNER_EMAIL, and E2E_OWNER_PASSWORD in the test process.",
    );
  }

  let parsedBaseURL: URL;
  try {
    parsedBaseURL = new URL(E2E_BASE_URL);
  } catch {
    throw new Error("E2E_BASE_URL must be the HTTPS origin of the production frontend.");
  }

  if (
    parsedBaseURL.protocol !== "https:" ||
    parsedBaseURL.pathname !== "/" ||
    parsedBaseURL.search ||
    parsedBaseURL.hash ||
    parsedBaseURL.origin === BACKEND_ORIGIN
  ) {
    throw new Error("E2E_BASE_URL must be the HTTPS origin of the production frontend.");
  }

  return {
    baseURL: parsedBaseURL.origin,
    email: E2E_OWNER_EMAIL,
    password: E2E_OWNER_PASSWORD,
  };
}

function apiURL(baseURL: string, path: string): string {
  return new URL(`/backend-api/api/v1${path}`, baseURL).toString();
}

function isPostTo(path: string) {
  return (response: { url(): string; request(): { method(): string } }) => {
    try {
      return (
        response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith(path)
      );
    } catch {
      return false;
    }
  };
}

function getDiagnosticPath(rawURL: string): string | undefined {
  try {
    const { pathname } = new URL(rawURL);
    if (
      pathname === "/login" ||
      pathname.includes("/auth/") ||
      pathname.startsWith("/api/") ||
      pathname.startsWith("/backend-api/")
    ) {
      return pathname;
    }
  } catch {
    return undefined;
  }
}

function getRequestFailureCategory(errorText: string | null | undefined): string {
  const message = errorText?.toLowerCase() ?? "";
  if (message.includes("timeout") || message.includes("timed out")) {
    return "timeout";
  }
  if (message.includes("name_not_resolved") || message.includes("dns")) {
    return "dns";
  }
  if (
    message.includes("connection_refused") ||
    message.includes("connection_reset") ||
    message.includes("failed_to_connect") ||
    message.includes("unreachable")
  ) {
    return "connection";
  }
  if (message.includes("ssl") || message.includes("tls") || message.includes("cert")) {
    return "tls";
  }
  if (message.includes("aborted")) {
    return "aborted";
  }
  return "network-error";
}

function addSafeAuthDiagnostics(page: Page): () => void {
  let enabled = true;

  page.on("request", (request) => {
    if (!enabled) return;
    const path = getDiagnosticPath(request.url());
    if (path) {
      console.info(`[prod-e2e] request ${request.method()} ${path}`);
    }
  });

  page.on("response", (response) => {
    if (!enabled) return;
    const path = getDiagnosticPath(response.url());
    if (path) {
      console.info(
        `[prod-e2e] response ${response.status()} ${response.request().method()} ${path}`,
      );
    }
  });

  page.on("requestfailed", (request) => {
    if (!enabled) return;
    const path = getDiagnosticPath(request.url());
    if (path) {
      console.warn(
        `[prod-e2e] request-failed ${request.method()} ${path} category=${getRequestFailureCategory(request.failure()?.errorText)}`,
      );
    }
  });

  return () => {
    enabled = false;
  };
}

function createOnePagePdf(content: string): Buffer {
  const escapedContent = content.replace(/([\\()])/g, "\\$1");
  const stream = `BT\n/F1 14 Tf\n50 740 Td\n(${escapedContent}) Tj\nET\n`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Length ${Buffer.byteLength(stream, "ascii")} >>\nstream\n${stream}endstream`,
  ];

  let pdf = "%PDF-1.4\n";
  const offsets = [0];
  for (const [index, object] of objects.entries()) {
    offsets.push(Buffer.byteLength(pdf, "ascii"));
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
  }

  const xrefOffset = Buffer.byteLength(pdf, "ascii");
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets.slice(1)) {
    pdf += `${offset.toString().padStart(10, "0")} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF\n`;

  return Buffer.from(pdf, "ascii");
}

async function signOutThroughUI(
  page: Page,
  baseURL: string,
  testDocumentId: string,
): Promise<void> {
  const logoutResponsePromise = page.waitForResponse(isPostTo("/api/v1/auth/logout"));
  await page.getByRole("button", { name: "Sign out" }).click();
  const logoutResponse = await logoutResponsePromise;
  expect(logoutResponse.status()).toBe(204);

  const sessionResponse = await page.context().request.get(
    apiURL(baseURL, "/auth/session"),
  );
  expect(sessionResponse.status()).toBe(401);

  const protectedResponse = await page.context().request.get(
    apiURL(baseURL, `/documents/${encodeURIComponent(testDocumentId)}`),
  );
  expect(protectedResponse.status()).toBe(401);

  const cookies = await page.context().cookies(baseURL);
  expect(cookies.some((cookie) => cookie.name === SESSION_COOKIE)).toBe(false);
}

function getMultiUserE2EEnvironment(): E2EEnvironment & {
  secondaryEmail: string;
  secondaryPassword: string;
} {
  const required = [
    ["E2E_BASE_URL", process.env.E2E_BASE_URL],
    ["E2E_OWNER_EMAIL", process.env.E2E_OWNER_EMAIL],
    ["E2E_OWNER_PASSWORD", process.env.E2E_OWNER_PASSWORD],
    ["E2E_SECONDARY_EMAIL", process.env.E2E_SECONDARY_EMAIL],
    ["E2E_SECONDARY_PASSWORD", process.env.E2E_SECONDARY_PASSWORD],
  ] as const;
  const missing = required
    .filter(([, value]) => !value)
    .map(([name]) => name);
  if (missing.length > 0) {
    throw new Error(`Set ${missing.join(", ")} in the test process.`);
  }

  const owner = getE2EEnvironment();

  return {
    ...owner,
    secondaryEmail: process.env.E2E_SECONDARY_EMAIL!,
    secondaryPassword: process.env.E2E_SECONDARY_PASSWORD!,
  };
}

async function loginThroughUI(
  page: Page,
  email: string,
  password: string,
) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  const loginResponsePromise = page.waitForResponse(
    isPostTo("/api/v1/auth/login"),
    { timeout: LOGIN_RESPONSE_TIMEOUT_MS },
  );
  await page.getByRole("button", { name: "Sign in" }).click();
  return loginResponsePromise;
}

async function expectSessionEmail(
  context: BrowserContext,
  baseURL: string,
  email: string,
): Promise<void> {
  const response = await context.request.get(apiURL(baseURL, "/auth/session"));
  expect(response.status()).toBe(200);
  const body = (await response.json()) as { email?: unknown };
  expect(typeof body.email).toBe("string");
  expect((body.email as string).toLowerCase()).toBe(email.trim().toLowerCase());
}

async function logoutTestContext(
  context: BrowserContext,
  baseURL: string,
  origin: string,
): Promise<void> {
  const logoutResponse = await context.request.post(
    apiURL(baseURL, "/auth/logout"),
    { headers: { Origin: origin } },
  );
  expect(logoutResponse.status()).toBe(204);

  const sessionResponse = await context.request.get(
    apiURL(baseURL, "/auth/session"),
  );
  expect(sessionResponse.status()).toBe(401);

  const cookies = await context.cookies(baseURL);
  expect(cookies.some((cookie) => cookie.name === SESSION_COOKIE)).toBe(false);
}

test("production owner completes PDF RAG workflow (ChromaDB/Groq diagnostics not verified)", async ({
  page,
}) => {
  const { baseURL, email, password } = getE2EEnvironment();
  const origin = new URL(baseURL).origin;
  const wrongPassword =
    password.slice(0, -1) + (password.endsWith("x") ? "y" : "x");
  const runId = randomUUID();
  const factToken = `KF-${randomBytes(5).toString("hex").toUpperCase()}`;
  const filename = `knowflow-production-e2e-${runId}.pdf`;
  const fact = `The unique calibration code in this production verification note is ${factToken}.`;
  const question =
    "What is the unique calibration code in the production verification note? Give the code exactly.";

  let sessionActive = false;
  let uploadedDocumentId: string | undefined;
  let createdConversationId: string | undefined;
  const stopAuthDiagnostics = addSafeAuthDiagnostics(page);

  test.info().annotations.push({
    type: "verification-gap",
    description:
      "Existing production APIs do not expose Gemini execution, Chroma vector metadata/counts, or the selected Groq provider; those diagnostics are not independently verified.",
  });

  try {
    await page.goto("/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(wrongPassword);
    const invalidLoginPromise = page.waitForResponse(
      isPostTo("/api/v1/auth/login"),
      { timeout: LOGIN_RESPONSE_TIMEOUT_MS },
    );
    await page.getByRole("button", { name: "Sign in" }).click();
    const invalidLogin = await invalidLoginPromise;
    expect(invalidLogin.status()).toBe(401);
    await expect(
      page.getByText("Invalid email or password", { exact: true }),
    ).toBeVisible();

    await page.getByLabel("Password").fill(password);
    const loginPromise = page.waitForResponse(
      isPostTo("/api/v1/auth/login"),
      { timeout: LOGIN_RESPONSE_TIMEOUT_MS },
    );
    await page.getByRole("button", { name: "Sign in" }).click();
    const loginResponse = await loginPromise;
    stopAuthDiagnostics();
    if (loginResponse.status() === 200) {
      sessionActive = true;
    }
    expect(loginResponse.status()).toBe(200);
    await expect(page).toHaveURL(/\/dashboard\/?$/);
    await expect(page.getByText("Connected workspace")).toBeVisible();

    const sessionCookie = (await page.context().cookies(baseURL)).find(
      (cookie) => cookie.name === SESSION_COOKIE,
    );
    expect(sessionCookie?.httpOnly).toBe(true);
    expect(sessionCookie?.secure).toBe(true);
    expect(sessionCookie?.sameSite).toBe("Lax");

    const authenticatedResponse = await page.context().request.get(
      apiURL(baseURL, "/auth/session"),
    );
    expect(authenticatedResponse.status()).toBe(200);

    await page.reload();
    await expect(page).toHaveURL(/\/dashboard\/?$/);
    await expect(page.getByText("Connected workspace")).toBeVisible();
    const refreshedSessionResponse = await page.context().request.get(
      apiURL(baseURL, "/auth/session"),
    );
    expect(refreshedSessionResponse.status()).toBe(200);

    await page.goto("/documents");
    await page.getByRole("button", { name: "Upload PDFs" }).click();
    const uploadDialog = page.getByRole("dialog", { name: "Add documents" });
    await uploadDialog.locator('input[type="file"]').setInputFiles({
      name: filename,
      mimeType: "application/pdf",
      buffer: createOnePagePdf(fact),
    });

    const uploadResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith("/api/v1/documents/upload"),
      { timeout: 240_000 },
    );
    await uploadDialog.getByRole("button", { name: "Add 1 document" }).click();
    const uploadResponse = await uploadResponsePromise;
    const uploadBody = (await uploadResponse.json().catch(() => null)) as
      | { document?: { id?: unknown; name?: unknown } }
      | null;
    if (
      typeof uploadBody?.document?.id === "string" &&
      uploadBody.document.name === filename
    ) {
      uploadedDocumentId = uploadBody.document.id;
    }
    expect(uploadResponse.status()).toBe(200);
    if (!uploadedDocumentId) {
      throw new Error("The production upload response did not include a document ID.");
    }
    const documentId = uploadedDocumentId;

    const documentStatusURL = apiURL(
      baseURL,
      `/documents/${encodeURIComponent(documentId)}`,
    );
    await expect
      .poll(
        async () => {
          const response = await page.context().request.get(documentStatusURL);
          if (!response.ok()) {
            return `HTTP_${response.status()}`;
          }
          const body = (await response.json()) as { status?: string };
          return body.status ?? "missing-status";
        },
        { timeout: 180_000, intervals: [1_000, 2_000, 5_000] },
      )
      .toBe("indexed");

    await page.goto(`/chat?docId=${encodeURIComponent(documentId)}`);
    await page.getByLabel("Your question").fill(question);
    await expect(
      page.getByRole("button", { name: "Send question" }),
    ).toBeEnabled();
    const conversationResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith("/api/v1/conversations"),
      { timeout: 60_000 },
    );
    const chatResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith("/api/v1/chat"),
      { timeout: 240_000 },
    );
    await page.getByRole("button", { name: "Send question" }).click();
    const conversationResponse = await conversationResponsePromise;
    const conversationBody = (await conversationResponse.json()) as {
      id?: unknown;
    };
    if (typeof conversationBody.id === "string") {
      createdConversationId = conversationBody.id;
    }
    expect(conversationResponse.status()).toBe(200);
    if (!createdConversationId) {
      throw new Error("The production chat response did not include a conversation ID.");
    }
    const conversationId = createdConversationId;
    const chatResponse = await chatResponsePromise;
    expect(chatResponse.status()).toBe(200);

    const chatBody = (await chatResponse.json()) as {
      message?: {
        content?: unknown;
        citations?: Array<{
          documentId?: unknown;
          page?: unknown;
          passage?: unknown;
        }>;
      };
    };
    const answer =
      typeof chatBody.message?.content === "string"
        ? chatBody.message.content
        : "";
    expect(answer.toUpperCase().includes(factToken)).toBe(true);

    const matchingCitation = chatBody.message?.citations?.find(
      (citation) =>
        citation.documentId === documentId &&
        citation.page === 1 &&
        typeof citation.passage === "string" &&
        citation.passage.toUpperCase().includes(factToken),
    );
    expect(Boolean(matchingCitation)).toBe(true);

    await expect(
      page.locator(".message-row.message-assistant .markdown-content").last(),
    ).toBeVisible();
    const answerVisibleInUI = await page
      .locator(".message-row.message-assistant .markdown-content")
      .last()
      .evaluate((element, marker) =>
        (element.textContent ?? "").toUpperCase().includes(marker),
        factToken,
      );
    expect(answerVisibleInUI).toBe(true);

    await expect(page.locator(".citation-pill").first()).toBeVisible();
    const citationVisibleInUI = await page
      .locator(".citation-pill")
      .evaluateAll(
        (elements, expected) =>
          elements.some((element) => {
            const text = element.textContent?.toLowerCase() ?? "";
            return (
              text.includes(expected.documentName.toLowerCase()) &&
              text.includes("p. 1")
            );
          }),
        { documentName: filename.replace(/\.pdf$/i, "") },
      );
    expect(citationVisibleInUI).toBe(true);

    const conversationDeletion = await page.context().request.delete(
      apiURL(baseURL, `/conversations/${encodeURIComponent(conversationId)}`),
      { headers: { Origin: origin } },
    );
    if (conversationDeletion.status() === 204) {
      createdConversationId = undefined;
    }
    expect(conversationDeletion.status()).toBe(204);
    const deletedConversation = await page.context().request.get(
      apiURL(baseURL, `/conversations/${encodeURIComponent(conversationId)}`),
    );
    expect(deletedConversation.status()).toBe(404);

    const deletionResponse = await page.context().request.delete(
      apiURL(baseURL, `/documents/${encodeURIComponent(documentId)}`),
      { headers: { Origin: origin } },
    );
    if (deletionResponse.status() === 204) {
      uploadedDocumentId = undefined;
    }
    expect(deletionResponse.status()).toBe(204);
    const deletedDocumentResponse = await page.context().request.get(
      documentStatusURL,
    );
    expect(deletedDocumentResponse.status()).toBe(404);
    await signOutThroughUI(page, baseURL, documentId);
    sessionActive = false;
  } finally {
    try {
      if (createdConversationId) {
        if (!sessionActive) {
          throw new Error("Cannot safely clean up the test conversation without its authenticated session.");
        }

        const deletionResponse = await page.context().request.delete(
          apiURL(
            baseURL,
            `/conversations/${encodeURIComponent(createdConversationId)}`,
          ),
          { headers: { Origin: origin } },
        );
        expect(deletionResponse.status()).toBe(204);
        const deletedConversation = await page.context().request.get(
          apiURL(
            baseURL,
            `/conversations/${encodeURIComponent(createdConversationId)}`,
          ),
        );
        expect(deletedConversation.status()).toBe(404);
      }
    } finally {
      try {
        if (uploadedDocumentId) {
          if (!sessionActive) {
            throw new Error("Cannot safely clean up the test document without its authenticated session.");
          }

          const deletionResponse = await page.context().request.delete(
            apiURL(
              baseURL,
              `/documents/${encodeURIComponent(uploadedDocumentId)}`,
            ),
            { headers: { Origin: origin } },
          );
          expect(deletionResponse.status()).toBe(204);
          const deletedDocumentResponse = await page.context().request.get(
            apiURL(
              baseURL,
              `/documents/${encodeURIComponent(uploadedDocumentId)}`,
            ),
          );
          expect(deletedDocumentResponse.status()).toBe(404);
        }
      } finally {
        if (sessionActive) {
          const logoutResponse = await page.context().request.post(
            apiURL(baseURL, "/auth/logout"),
            { headers: { Origin: origin } },
          );
          expect(logoutResponse.status()).toBe(204);
          sessionActive = false;
        }
      }
    }
  }
});

test("production secondary user cannot access an owner's document", async ({
  browser,
}) => {
  const {
    baseURL,
    email: ownerEmail,
    password: ownerPassword,
    secondaryEmail,
    secondaryPassword,
  } = getMultiUserE2EEnvironment();
  const origin = new URL(baseURL).origin;
  const runId = randomUUID();
  const filename = `knowflow-production-isolation-${runId}.pdf`;
  const ownerFact = `This temporary isolation test document belongs only to the owner. Run ${runId}.`;

  let ownerContext: BrowserContext | undefined;
  let secondaryContext: BrowserContext | undefined;
  let ownerPage: Page | undefined;
  let secondaryPage: Page | undefined;
  let ownerSessionActive = false;
  let secondarySessionActive = false;
  let uploadedDocumentId: string | undefined;

  try {
    const activeOwnerContext = await browser.newContext({ baseURL });
    ownerContext = activeOwnerContext;
    const activeSecondaryContext = await browser.newContext({ baseURL });
    secondaryContext = activeSecondaryContext;
    ownerPage = await activeOwnerContext.newPage();
    secondaryPage = await activeSecondaryContext.newPage();
    const ownerRequest = activeOwnerContext.request;

    const ownerLoginResponse = await loginThroughUI(
      ownerPage,
      ownerEmail,
      ownerPassword,
    );
    if (ownerLoginResponse.status() === 200) {
      ownerSessionActive = true;
    }
    expect(ownerLoginResponse.status()).toBe(200);
    await expect(ownerPage).toHaveURL(/\/dashboard\/?$/);
    await expectSessionEmail(activeOwnerContext, baseURL, ownerEmail);

    await ownerPage.goto("/documents");
    await ownerPage.getByRole("button", { name: "Upload PDFs" }).click();
    const uploadDialog = ownerPage.getByRole("dialog", {
      name: "Add documents",
    });
    await uploadDialog.locator('input[type="file"]').setInputFiles({
      name: filename,
      mimeType: "application/pdf",
      buffer: createOnePagePdf(ownerFact),
    });

    const uploadResponsePromise = ownerPage.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith(
          "/api/v1/documents/upload",
        ),
      { timeout: 240_000 },
    );
    await uploadDialog.getByRole("button", { name: "Add 1 document" }).click();
    const uploadResponse = await uploadResponsePromise;
    const uploadBody = (await uploadResponse.json().catch(() => null)) as
      | { document?: { id?: unknown } }
      | null;
    if (typeof uploadBody?.document?.id === "string") {
      uploadedDocumentId = uploadBody.document.id;
    }
    expect(uploadResponse.status()).toBe(200);
    if (!uploadedDocumentId) {
      throw new Error(
        "The isolation test upload response did not include a document ID.",
      );
    }
    const ownerDocumentId = uploadedDocumentId;
    const ownerDocumentURL = apiURL(
      baseURL,
      `/documents/${encodeURIComponent(ownerDocumentId)}`,
    );
    await expect
      .poll(
        async () => (await ownerRequest.get(ownerDocumentURL)).status(),
        { timeout: 30_000, intervals: [500, 1_000, 2_000] },
      )
      .toBe(200);

    const secondaryLoginResponse = await loginThroughUI(
      secondaryPage,
      secondaryEmail,
      secondaryPassword,
    );
    if (secondaryLoginResponse.status() === 200) {
      secondarySessionActive = true;
    }
    expect(secondaryLoginResponse.status()).toBe(200);
    await expect(secondaryPage).toHaveURL(/\/dashboard\/?$/);
    await expectSessionEmail(activeSecondaryContext, baseURL, secondaryEmail);

    const secondaryDocumentsResponse = await activeSecondaryContext.request.get(
      apiURL(baseURL, "/documents"),
    );
    expect(secondaryDocumentsResponse.status()).toBe(200);
    const secondaryDocuments =
      (await secondaryDocumentsResponse.json()) as Array<{
        id?: unknown;
      }>;
    expect(Array.isArray(secondaryDocuments)).toBe(true);
    expect(secondaryDocuments).toEqual([]);

    await secondaryPage.goto("/documents");
    await expect(
      secondaryPage.getByText("No documents here yet", { exact: true }),
    ).toBeVisible();

    const foreignDocumentResponse = await activeSecondaryContext.request.get(
      ownerDocumentURL,
    );
    expect(foreignDocumentResponse.status()).toBe(404);
    await expectSessionEmail(activeSecondaryContext, baseURL, secondaryEmail);
    await expectSessionEmail(activeOwnerContext, baseURL, ownerEmail);
  } finally {
    try {
      if (uploadedDocumentId) {
        if (!ownerContext || !ownerSessionActive) {
          throw new Error(
            "Cannot safely clean up the isolation test document without the owner session.",
          );
        }

        await expectSessionEmail(ownerContext, baseURL, ownerEmail);
        const deletionResponse = await ownerContext.request.delete(
          apiURL(
            baseURL,
            `/documents/${encodeURIComponent(uploadedDocumentId)}`,
          ),
          { headers: { Origin: origin } },
        );
        expect(deletionResponse.status()).toBe(204);

        const deletedDocumentResponse = await ownerContext.request.get(
          apiURL(
            baseURL,
            `/documents/${encodeURIComponent(uploadedDocumentId)}`,
          ),
        );
        expect(deletedDocumentResponse.status()).toBe(404);
      }
    } finally {
      try {
        if (secondaryContext && secondarySessionActive) {
          await logoutTestContext(secondaryContext, baseURL, origin);
          secondarySessionActive = false;
        }
      } finally {
        try {
          if (ownerContext && ownerSessionActive) {
            await logoutTestContext(ownerContext, baseURL, origin);
            ownerSessionActive = false;
          }
        } finally {
          try {
            await secondaryContext?.close();
          } finally {
            await ownerContext?.close();
          }
        }
      }
    }
  }
});
