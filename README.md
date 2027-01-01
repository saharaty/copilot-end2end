# Document Copilot

An internal AI chatbot that lets analysts query a corpus of documents in plain English and get sourced, citable answers.

## The client

**Driftwood Capital** — fictional independent investment research firm. Their analysts spend half their week reading 10-Ks and 10-Qs before they can produce any original analysis. Document Copilot eats that intake work so they can skip straight to insight.

Full brief: [docs/client-brief.md](docs/client-brief.md)

## Stack

| Layer              | Choice                                               |
| ------------------ | ---------------------------------------------------- |
| Backend            | Python + FastAPI                                     |
| Frontend           | Vite + React SPA + TypeScript                        |
| Database           | Supabase Postgres (users, chats, documents, chunks)  |
| Migrations         | SQLAlchemy models + Alembic                          |
| Retrieval          | Supabase `pgvector` + Postgres full-text search      |
| Auth               | Supabase Auth (email only)                           |
| Hosting            | Railway                                              |
| LLM + embeddings  | Google AI Studio (Gemini Flash / Embedding 2)         |

## Repo layout

```text
document-copilot/
├── AGENTS.md           # agent instructions (read first)
├── README.md           # this file
├── data/               # local corpus + download script (payloads gitignored)
├── docs/
│   └── client-brief.md # the client one-pager
├── backend/            # FastAPI service
└── frontend/           # React SPA (Vite)
```

## Prerequisites

Install these before setting up `backend/` or `frontend/`:

| Tool | Version | Used for | Install |
| ---- | ------- | -------- | ------- |
| [Python](https://www.python.org/downloads/) | 3.12+ | Backend runtime | OS package manager or python.org |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | latest | Backend deps + `data/download.py` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| [Node.js](https://nodejs.org/) | 20+ (LTS) | Frontend toolchain | nodejs.org or `nvm install --lts` |
| [pnpm](https://pnpm.io/installation) | latest | Frontend package manager | `corepack enable && corepack prepare pnpm@latest --activate` |

You also need accounts/keys for external services once the app is wired up. Start with [docs/guides/supabase-setup.md](docs/guides/supabase-setup.md) (account + project), then create a [Google AI Studio API key](https://aistudio.google.com/app/apikey) for Gemini generation and embeddings.

## Running locally

### Configure environment

From the repository root, copy the example files only when local env files do
not already exist:

```bash
test -f backend/.env || cp backend/.env.example backend/.env
test -f frontend/.env || cp frontend/.env.example frontend/.env
```

Set the following values in `backend/.env`:

- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY` from
  Supabase Project Settings → API. Keep the service-role key backend-only.
- `DATABASE_URL` using the **direct/session** database connection from
  Supabase Project Settings → Database (not the transaction pooler). For
  example: `postgresql+psycopg://postgres:<password>@db.<project-ref>.supabase.co:5432/postgres`.
- `GOOGLE_AI_STUDIO_API_KEY` from Google AI Studio. The chat and embedding model
  names have defaults in `backend/.env.example`.
- `ALLOWED_ORIGINS=http://localhost:5173` for the local Vite origin.

Set `VITE_API_BASE_URL=http://localhost:8000`,
`VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY` in `frontend/.env`. Only
browser-safe Supabase values belong in this file; never put the service-role
key or database URL in frontend configuration.

### Start the backend

In terminal 1, from the repository root:

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`; check
`http://localhost:8000/health` for the health response.

### Start the frontend

In terminal 2, from the repository root:

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open the Vite URL (normally `http://localhost:5173`) and sign in with a user
created through the app's email sign-up flow. Supabase email-confirmation
settings determine whether the address must be confirmed before login.

### Load or update the sample corpus

The sample SEC filings, conversion, and ingestion workflow is documented in
[data/README.md](data/README.md). In short, from the repository root, download
the sample if needed, convert filings to Markdown, then ingest them:

```bash
uv run data/download.py
uv run --project backend data/convert_html_to_markdown.py
uv run --project backend python backend/ingest/chunk_and_embed.py --all --skip-existing
```

Use `--force` instead of `--skip-existing` to rebuild stored chunks and
embeddings after changing the source content, chunking pipeline, or embedding
model. Changing embedding models requires a full rebuild.

Setup guides:

- [Supabase](docs/guides/supabase-setup.md) — account, hosted project (dashboard or CLI)
- [Backend](docs/guides/backend-setup.md)
- [Frontend](docs/guides/frontend-setup.md)

## Sample SEC data

Use the standalone downloader to fetch a small local 10-K sample from SEC EDGAR.
Edit the params at the top of `data/download.py`, especially `USER_AGENT`, then run:

```bash
uv run data/download.py
```

By default this downloads the latest 5 10-K filings for AAPL, MSFT, NVDA, AMZN, and GOOGL into year folders under `data/downloads/` and writes a `manifest.json`.
Downloaded files are gitignored; the `data/` folder itself stays in git for the script and notes.
