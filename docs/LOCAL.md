# Local development (start here)

**Current focus:** run Peggy on your machine (solo SQLite or signed-in Supabase). Hosted API is Render + Qdrant Cloud — [SCALE.md](SCALE.md).

Everything runs **without Docker**:

| Component | Where | Data |
|-----------|-------|------|
| **Qdrant** | `localhost:6333` | `data/qdrant/` (or `PEGGY_QDRANT_DATA`) |
| **API** | `localhost:8000` | `services/peggy-api/data/peggy.db` (SQLite) |
| **Web** | `localhost:3000` | — |
| **LLM** | Ollama | `localhost:11434` |

## One-time setup

```bash
chmod +x scripts/*.sh
./scripts/setup-local.sh
./scripts/install-qdrant.sh   # once, if Qdrant not installed
```

Copy env templates (setup-local.sh does this if missing):

```bash
cp services/peggy-api/.env.example services/peggy-api/.env
cp apps/web/.env.example apps/web/.env.local
```

Edit `services/peggy-api/.env` — **solo local defaults**:

```env
LLM_PROVIDER=ollama
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
NCBI_EMAIL=you@university.ac.za
QDRANT_URL=http://localhost:6333
AUTH_REQUIRED=false
CORS_ORIGINS=http://localhost:3000,http://localhost:3001
```

Edit `apps/web/.env.local`:

```env
NEXT_PUBLIC_SOLO_LOCAL=true
NEXT_PUBLIC_API_URL=http://localhost:8000
```

**Solo mode** skips Supabase sign-in. The API uses `dev-user` and SQLite. No cloud API or Qdrant required. Original uploads are stored under `services/peggy-api/data/uploads` (gitignored). To move a project to hosted Peggy, use **Download transfer pack** locally and **Import transfer pack** on the hosted API.

**Signed-in local** (your current web setup): set `NEXT_PUBLIC_SOLO_LOCAL=false` in `.env.local` and on the API:

```env
AUTH_REQUIRED=true
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_JWT_SECRET=...
SUPABASE_SERVICE_ROLE_KEY=...   # Storage; required whenever DATABASE_URL is set
DATABASE_URL=postgresql://...   # same Supabase Postgres as production
QDRANT_URL=http://localhost:6333
```

After changing `.env`, restart the API (`./scripts/start-local.sh stop` then start again). Uvicorn reload does not reload env vars. `/health` should show `"storage": true` and `"storage_configured": true`.

Web and API must agree: solo + `AUTH_REQUIRED=false`, or sign-in + `AUTH_REQUIRED=true`. Mismatch causes empty profile/workspaces while sign-in still works.

**Vercel hitting your Mac:** If Vercel’s `NEXT_PUBLIC_API_URL` is `http://localhost:8000`, the deployed site only talks to your local API when you browse from this machine. Set Vercel to your Render URL (or pause Vercel) and keep `localhost:8000` only in `.env.local`.

**iCloud Drive:** Repos under `Mobile Documents/com~apple~CloudDocs` automatically store Qdrant data at `~/.local/share/peggy-qdrant` (WAL files break on iCloud). Override with `PEGGY_QDRANT_DATA` if needed.

Install Ollama: [ollama.com/download](https://ollama.com/download), then:

```bash
ollama pull llama3.2
# Ollama menu bar app, or: ollama serve
```

## Daily workflow

**Option A — two terminals (recommended)**

```bash
./scripts/start-local.sh          # terminal 1 — Qdrant + API in background
cd apps/web && npm run dev        # terminal 2 — http://localhost:3000
```

Stop background services: `./scripts/start-local.sh stop`

**Option B — three terminals (logs visible)**

```bash
./scripts/start-qdrant.sh         # terminal 1
./scripts/start-api.sh            # terminal 2
cd apps/web && npm run dev        # terminal 3
```

**Health check**

```bash
./scripts/check-local.sh
curl -s http://localhost:8000/setup/checks | python3 -m json.tool
./scripts/smoke-local.sh          # after ingest
```

Open http://localhost:3000 — no login screen in solo mode. Setup check UI: http://localhost:3000/setup/checks.

## Add content

| What | Where |
|------|-------|
| New project | `/projects/new`: (1) name, type, field, start (2) idea suggestions / gap scan / proposal review (3) AI |
| Literature PDFs / PubMed | **Validate → Literature search** (`/validate/literature`) |
| Your findings | **Results → Findings** (`/results/findings`) — summary, upload, and tags on one page |
| Study design drafts | **Study Design** (`/study-design/*`) — saved per workspace |
| Batch test PDFs | `python3 scripts/ingest-test-pdfs.py` |

### Sensitive study design data

For samples, ethics notes, and methods/analysis plans, prefer the **local Ollama stack** (`LLM_PROVIDER=ollama`). Cloud LLMs may receive de-identified planning text. Do not enter patient names, MRNs, or contact details. See [SECURITY.md](SECURITY.md).

## When you want sign-in again

Set in `apps/web/.env.local`:

```env
NEXT_PUBLIC_SOLO_LOCAL=false
NEXT_PUBLIC_SUPABASE_URL=...
NEXT_PUBLIC_SUPABASE_ANON_KEY=...
```

And in `services/peggy-api/.env`: `AUTH_REQUIRED=true` + Supabase vars. Use **Password** sign-in on localhost. See [AUTH.md](AUTH.md).

## Supabase auth (optional, not needed for solo local)

1. Run migrations in order in the Supabase SQL Editor: `001` through `031_papers_guidance_role.sql` (see [DATABASE.md](DATABASE.md))
2. Redirect URLs: `http://localhost:3000/auth/callback` and your Vercel URL
3. Password sign-in recommended for local dev
4. Use the **transaction pooler** URI (port **6543**) for `DATABASE_URL`; restart API after env changes

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| UI hits Render / prod API | You are on the hosted site, or `.env.local` still has `NEXT_PUBLIC_API_URL=https://peggy-api.onrender.com`. Local: `http://localhost:8000`. Restart `npm run dev` after changing env. |
| CORS preflight 503/429 on `peggy-api.onrender.com` | Render is asleep or rate-limited; OPTIONS never reaches FastAPI so the browser reports CORS. Open `/health` on the API, wait for spin-up, retry. Local web should not call Render. |
| Empty profile/workspaces after sign-in | Web uses Supabase (`NEXT_PUBLIC_SOLO_LOCAL=false`) but API has `AUTH_REQUIRED=false` or no `DATABASE_URL` — align both sides per [LOCAL.md](LOCAL.md) signed-in local block |
| Sign-in works, then Home/projects never load | Local API is down or crash-looping (`curl http://localhost:8000/health`). Python 3.9 cannot import `str \| None` without `from __future__ import annotations`. Check `.local-run/api.log`, then restart `./scripts/start-local.sh` |
| Postgres `prepared statement "__asyncpg_stmt_*" does not exist` | Supabase **transaction pooler** + asyncpg — use pooler URI (port 6543) and restart API (uses `statement_cache_size=0`) |
| Dev on port **3001**, data never loads | Stale process on 3000; Next picks 3001 but API CORS may only allow 3000. Kill port 3000 (`lsof -ti:3000 | xargs kill`) and restart `npm run dev`, or add `http://localhost:3001` to API `CORS_ORIGINS` and restart API |
| `__webpack_modules__[moduleId] is not a function` | Stop all `next dev` processes, `rm -rf apps/web/.next`, restart `dev` once |
| Next infers the wrong Turbopack root / two lockfiles | Keep only `apps/web/package-lock.json`. `next.config.js` sets `turbopack.root` to `apps/web`. Restart `npm run dev`. |
| Turbopack waiting for the filesystem to settle | iCloud is touching `node_modules`. Wait, or keep the repo local and sync later. |
| Redirect to `/login` | `NEXT_PUBLIC_SOLO_LOCAL=true` in `.env.local` |
| Login `Failed to fetch` | Supabase project paused or unreachable — restore/unpause in Supabase dashboard, or use solo local (`NEXT_PUBLIC_SOLO_LOCAL=true`) |
| `Qdrant not found` | `./scripts/install-qdrant.sh` |
| Qdrant panic / `Wal error: Kind(WouldBlock)` | iCloud can lock WAL files under `data/qdrant/`. Run `./scripts/start-local.sh stop`, then `./scripts/reset-qdrant.sh`, then start again. Re-ingest after reset. For a permanent fix, keep the repo on iCloud but set `PEGGY_QDRANT_DATA=$HOME/.local/share/peggy-qdrant` (see below). |
| `qdrant: false` on dashboard | `./scripts/start-qdrant.sh` or `./scripts/start-local.sh` |
| `llm_reachable: false` | Start Ollama + `ollama pull llama3.2` |
| `embeddings: hash-fallback` | `pip install sentence-transformers` in API venv |
| PubMed ingest fails | Set `NCBI_EMAIL` in API `.env` |
| Ingest `Internal server error` | API `.env` still on cloud Qdrant or Postgres — use local `QDRANT_URL=http://localhost:6333`, comment out `DATABASE_URL`, set `AUTH_REQUIRED=false`, restart API. Run `./scripts/check-local.sh` — need `qdrant: true` in `/health`. |
| Cloud Qdrant / Render down | Expected — use local URLs above |
| Papers missing after upgrade to workspace-scoped corpus | Pre-migration papers have `workspace_id` NULL — run backfill SQL in [DATABASE.md](DATABASE.md) or re-ingest into the project |
| PDF preview says original file not stored | Hosted: API must have `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`; upload fails until both are set. Then re-upload (old files that never reached the bucket cannot be recovered). Solo: open Literature or Reading journal once (`POST /corpus/migrate-files`) or re-upload. |
| Need a clean literature set | Literature table or Reading journal: delete one paper, or Delete all (project-scoped on the literature table; all projects if Reading journal filter is All). Ethics and samples stay. |

## Supabase keep-alive

Free-tier Supabase projects pause after ~7 days without traffic. A scheduled workflow pings auth and REST weekly:

- Workflow: [`.github/workflows/supabase-keepalive.yml`](../.github/workflows/supabase-keepalive.yml)
- Schedule: Mondays 09:00 UTC (plus manual **workflow_dispatch**)
- Repo secrets: `SUPABASE_URL`, `SUPABASE_ANON_KEY`, optional `DATABASE_URL`

This prevents pause during dev; it does not unpause an already-paused project (restore in the Supabase dashboard).

## Tests

```bash
cd services/peggy-api && source .venv/bin/activate && pytest -v
```

Web data loading (server prefetch, not browser Supabase catalog): [DATA_FETCHING.md](DATA_FETCHING.md).

Production path (later): [SCALE.md](SCALE.md)
