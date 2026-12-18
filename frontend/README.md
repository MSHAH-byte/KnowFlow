# KnowFlow AI frontend

KnowFlow AI is a browser-local research workspace MVP built with Next.js App Router, React, strict TypeScript, and Tailwind CSS. It is intentionally independent of the repository's Python RAG project.

## Run locally

```powershell
cd frontend
npm.cmd install
Copy-Item .env.example .env.local
npm.cmd run dev
```

Open http://localhost:3000. The workspace starts with sample documents and research threads. UI state is saved in browser `localStorage`; PDF binaries are never stored there.

## Demo behavior

- PDF selection, validation, and each file's processing lifecycle are simulated in the browser. No file is uploaded to a server or indexed in ChromaDB.
- The chat service returns clearly labeled sample answers and illustrative citations. It does not call Ollama, Groq, or another model.
- Files with `fail` in the name demonstrate an isolated ingestion failure. Retry completes the simulation.
- `src/lib/api.ts` contains the typed service boundary. Mock services are used by default. `NEXT_PUBLIC_USE_MOCK_API=false` selects the HTTP adapter at `NEXT_PUBLIC_API_URL`.

## Production owner authentication

The backend has one configured owner account and database-backed sessions. Set `OWNER_EMAIL` and `OWNER_PASSWORD_HASH` in Render; never set a plaintext password. Generate a scrypt hash from the backend directory with:

```powershell
python -c "from getpass import getpass; from app.auth_security import hash_password; print(hash_password(getpass('Owner password: ')))"
```

Also set `AUTH_SESSION_TTL_SECONDS`, `APP_ENV=production`, the Neon pooled `DATABASE_URL`, the direct `MIGRATION_DATABASE_URL`, `FRONTEND_ORIGIN`, and `GROQ_API_KEY` in Render. Apply the new Alembic revision before starting the authenticated API.

On Vercel, set `NEXT_PUBLIC_USE_MOCK_API=false`, `NEXT_PUBLIC_API_URL=/backend-api`, and the server-only `KNOWFLOW_BACKEND_URL` to the Render service origin. Vercel's external rewrite proxies API requests through the frontend origin, avoiding cross-site session cookies on the default Vercel and Render domains. Set `FRONTEND_ORIGIN` to the exact Vercel production origin. Authenticated API writes require that exact `Origin`.

The API uses an `HttpOnly`, `Secure` production cookie and validates an opaque token against its hashed, expiring database session record. Sign-out revokes the session. No public registration is provided.

## Checks

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```

## Browser E2E tests

Install project dependencies, then install the Playwright Chromium browser once:

```powershell
npm.cmd install
npx playwright install chromium
```

Run the mock-mode browser suite (Playwright starts a local Next.js development server on port 3100):

```powershell
npm.cmd run test:e2e
```

Open the most recent HTML report with:

```powershell
npm.cmd run test:e2e:report
```

The initial suite covers the browser-local demo only. It verifies dashboard and navigation, document search and simulated PDF processing, simulated chat and history, and settings. It does not upload files to the backend or call an LLM. API-mode coverage is kept separate and skipped until a backend can be configured with isolated database, Chroma, and storage paths.

The shared TypeScript contracts live in `src/types/knowflow.ts`; central seed data is in `src/data/seed.ts`; app-wide reducer state and browser metadata persistence are in `src/context/workspace-context.tsx`.
