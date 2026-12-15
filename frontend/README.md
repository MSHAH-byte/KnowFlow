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
- `src/lib/api.ts` contains the typed service boundary. Mock services are used by default. `NEXT_PUBLIC_USE_MOCK_API=false` selects the HTTP adapter when a compatible backend is provided at `NEXT_PUBLIC_API_URL`; the adapter is a contract scaffold and has not been integration-tested against a backend.

## Checks

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```

The shared TypeScript contracts live in `src/types/knowflow.ts`; central seed data is in `src/data/seed.ts`; app-wide reducer state and browser metadata persistence are in `src/context/workspace-context.tsx`.
