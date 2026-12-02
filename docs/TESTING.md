# Peggy testing strategy

## Pyramid

```
        E2E              Playwright smokes in apps/web/e2e (skip if API down)
       /         \
  Integration      API routes, upload, live Qdrant (optional)
 /               \
Unit (many)        chunker, pubmed, dedup, intent, pdf, llm health, analysis rows, agent tools
```

## Backend (`services/peggy-api/tests/`)

**Stack:** pytest, pytest-asyncio, httpx, pytest-mock

| Suite | File | Covers |
|-------|------|--------|
| Unit | `test_chunker.py` | Text chunking |
| Unit | `test_pdf.py` | PDF extraction |
| Unit | `test_dedup.py` | `catalog.record_paper` duplicate logic |
| Unit | `test_intent.py` | Chat mode detection |
| Unit | `test_llm_health.py` | Ollama/Groq health helpers |
| Unit | `test_gemini_model.py` | Retired Gemini ids; fallback model list |
| Unit | `test_agent_tools.py` | Agent tool registry + mode filters |
| Unit | `test_complete_with_tools.py` | Groq/OpenAI/Ollama tool parsing |
| Unit | `test_agent_loop.py` | ReAct loop, max_steps truncation |
| Unit | `test_agent_memory.py` | SQLite session roundtrip |
| Unit | `test_agent_prompts.py` | `build_agent_system_prompt` |
| Unit | `test_phi_guard.py` | PHI heuristics and identifiable-samples gate |
| Unit | `test_policy.py` | `strict` blocks LLM; unpaid Gemini does not |
| Unit | `test_analysis_tool_rows.py` | Reject/strip `analysisTool.rows` |
| Unit | `test_compute_profiles.py` | Compute profile roundtrip; `lastRegression` allowlist |
| Unit | `test_analysis_routes.py` | Methods extraction module; route build; stale; analysis_runs |
| Unit | `test_no_debug_agent_log.py` | `debug_agent_log` removed |
| Unit | `test_isolation_canary.py` | Qdrant filter includes user + workspace |
| Unit | `test_upload_guardrails.py` | LLM source filters; Storage paths; hosted put requires Storage credentials; legacy file migrate + delete; bucket prefix strip |
| Unit | `test_calendar_recurrence.py` | Series expand; until; skipped occurrences |
| Unit | `test_pg_datetime.py` | Workspace `last_opened_at` ISO-Z strings for asyncpg |
| Unit | `test_study_design_merge.py` | Workspace study_design deep merge |
| Unit | `test_project_admin.py` | `project_admin` row ↔ API camelCase |
| Unit | `test_calendar_sync.py` | Ethics/project-admin date → ISO start |
| Unit | `test_document_seed.py` | Seed apply empty-vs-overwrite; JSON field map |
| Unit | `test_setup_suggestions.py` | New-project step 2 JSON field map; unknown country dropped |
| Unit | `test_guidance_prompt.py` | SOP / required-method text in methods prompts |
| Unit | `test_secrets.py` / `test_llm_settings.py` | Fernet roundtrip; GET omits `api_key`; BYOK `get_llm`; tighter token cap; RLS table list in SQL |
| Integration | `test_api.py` | Health, corpus, chat, gap, ingest queue (`workspace_id` required on chat/gap/agent) |
| Integration | `test_study_design.py` | GET/PATCH study-design; ethics/methods workflows |
| Integration | `test_upload.py` | PDF upload + duplicate response |
| Integration | `test_qdrant_search.py` | `query_points` contract; optional live Qdrant |

**Run:**

```bash
cd services/peggy-api
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

Skip live Qdrant test in CI/offline:

```bash
pytest -m "not integration"
```

(`test_search_live_qdrant_when_running` is marked `@pytest.mark.integration`.)

## Frontend (`apps/web/`)

**Vitest** (`npm test` in `apps/web`): `columnStats`, `analysisRun`, upload guard, registry, OLS fixture, script templates (including `.gitignore` patterns). Fixtures in `fixtures/analysis/`. Data loading: server prefetch + TanStack hydrate, documented in [DATA_FETCHING.md](DATA_FETCHING.md).

CI today: `npm ci`, `npm test`, `npm run build` (see `.github/workflows/test.yml`). Keep `package-lock.json` in sync with `package.json` (includes `@playwright/test` for `npm run test:e2e`).

## CI (GitHub Actions)

- **api job:** `pytest -v` (no Qdrant container — mocked/live-skip tests)
- **web job:** Node 22, `npm ci`, `npm audit --omit=dev --audit-level=high`, `npm run build`
- **supabase-keepalive:** [`.github/workflows/supabase-keepalive.yml`](../.github/workflows/supabase-keepalive.yml) — weekly Supabase ping; test manually via **Actions → Supabase keep-alive → Run workflow**

## Smoke scripts (manual)

**Local** (Qdrant + API on localhost):

```bash
./scripts/smoke-local.sh
```

**Render / hosted API:**

```bash
API_URL=https://your-peggy-api.onrender.com ./scripts/smoke-remote.sh
# Optional full checks with Supabase JWT:
API_URL=https://... SMOKE_AUTH_TOKEN=<access_token> ./scripts/smoke-remote.sh
```

Env template for Render: [`services/peggy-api/.env.render.example`](../services/peggy-api/.env.render.example).

**Catalog vs Supabase migrations (SQLite + optional Postgres):**

```bash
cd services/peggy-api && .venv/bin/python scripts/verify_catalog_alignment.py
```

## Priority order

1. ~~Unit: chunker, dedup, intent~~ (done)
2. ~~Integration: routes + qdrant search contract~~ (done)
3. Frontend Vitest for critical paths
4. Auth tests after [AUTH.md](AUTH.md)
5. Playwright: `cd apps/web && npx playwright test` (skips if API is down)
