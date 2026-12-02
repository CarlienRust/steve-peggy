# Database & backend provider

## Current state

| Store | Local dev / tests | With `DATABASE_URL` set |
|-------|-------------------|-------------------------|
| **Vectors** | Local Qdrant or **Qdrant Cloud** | Qdrant Cloud on Render |
| **Catalog** | SQLite via `sqlite_catalog.py` | Postgres via `pg_catalog.py` (Supabase) |
| **Auth** | `AUTH_REQUIRED=false` → `dev-user` | Supabase JWT → real `user_id` |
| **Dedup** | Per `user_id` + `source_type` | Same + partial unique indexes in Postgres |

Facade: `core/store/catalog.py` delegates to SQLite or Postgres based on **`DATABASE_URL`**. When set, `SQLITE_DB` is ignored.

## Supabase project (env only — not in repo)

| Setting | Value |
|---------|--------|
| Project ref | `lmaugorqwhdnotpcqnnf` |
| Region | `eu-west-1` |
| URL | `https://lmaugorqwhdnotpcqnnf.supabase.co` |

## Connection string (`DATABASE_URL`)

1. Supabase Dashboard → **Settings** → **Database**
2. **Connection string** → **URI** → **Transaction pooler** (port **6543**)
3. Replace password with your database password (not anon key, not JWT secret)

Set on `services/peggy-api/.env` (local) and Render Environment. Details: [ENV.md](ENV.md).

Use the **transaction pooler** URI (port **6543**), not the direct session connection. The API sets `statement_cache_size=0` on asyncpg so prepared statements work through PgBouncer.

## Migration

Run `services/peggy-api/migrations/001_supabase_initial.sql` in the Supabase SQL editor, then later migrations **in numeric order** through `031_papers_guidance_role.sql`. SQLite applies the same shape on API startup via `sqlite_catalog.init_catalog()` (no manual SQL locally).

### Verify alignment (local + hosted)

```bash
cd services/peggy-api
.venv/bin/python scripts/verify_catalog_alignment.py
```

With `DATABASE_URL` in `.env`, the script also checks Postgres `public` tables and `papers` columns. On Render, `GET /health` must show `storage: true` and `storage_configured: true` when uploads should work (`SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY`, private bucket `peggy-uploads`). Create the bucket in Supabase Storage if missing; migration `027` adds owner policies (API uploads use the **service role**, not browser JWT).

| Concern | Local (no `DATABASE_URL`) | Hosted (Render + Supabase) |
|--------|---------------------------|----------------------------|
| Catalog | SQLite file `SQLITE_DB` | Postgres via pooler `:6543` |
| Files | `UPLOAD_DIR` + `local:{path}` keys | `sb:{path}` in `peggy-uploads` + ephemeral cache under `UPLOAD_DIR` |
| Study design / settings | `study_design` table + `workspaces.settings` JSON | Same columns (JSONB) |
| New Batch 24/25 fields | JSON only (`settings.project_idea`, `samples.validatedDatasetPaperId`, `aims_objectives_signoff`, plan `draftStatus`) | Same — no new SQL migrations required | `031` adds `papers.guidance_role` (`sop` \| `required_method` \| empty) for methods/analysis must-follow text. `017` adds optional `researcher_profiles.orcid`. `018` adds `workspaces.aims` JSONB (overall + specific aims). `019` creates `user_calendar_events`. `020` adds `papers.notes` and `papers.read_at`. `021` creates `lab_book_entries`. `022` adds `user_calendar_events.recurrence` and `recurrence_until` (occurrences are expanded on list, one stored row). `analysis_plan` JSONB already holds `covariateEntries` and `adhocAnalyses`. `001` creates:

- `papers`, `ingest_jobs`, `feedback_queue`, `agent_sessions`, `agent_messages`
- `user_id UUID NOT NULL REFERENCES auth.users(id)` on all owner tables
- Partial unique indexes for dedup per user + source type
- RLS policies `auth.uid() = user_id`

`007_study_design.sql` creates **one row per project** in `study_design` (`workspace_id` primary key) with JSON columns for samples, ethics, budget, methods plan, analysis plan, and proposal. Client merge also supports `outputs` (abstract versions and table drafts). There is no `outputs` SQL column: PATCH nests `outputs` inside the `proposal` JSON (same pattern as `analysisTool` inside `analysis_plan`). Save updates the column for that section. Existing `workspaces.study_design` JSON is copied in once.

`008_findings_summary.sql` creates **one row per account** in `findings_summaries`. Uploading findings rebuilds `summary`, `points`, and `source_count`.

`009_objective_links.sql` adds `objective_links JSONB` on `study_design` (default `{"findingLinks":[]}`). Workspace `objectives` JSON is `{ id, text, status, aimId? }[]` at read time. `018_workspace_aims.sql` adds `workspaces.aims` JSONB (`{ id, text, role }[]`). `workspaces.aim` remains the overall-aim text mirror. Settings still mirror `aims` for older rows.

Analysis plan JSON may include `covariateEntries[]` (`description`, `scope` project|aim|objective, `scopeId`) and optional `adhocAnalyses[]` (sensitivity/ad hoc tests). Methods and analysis plans may set `draftStatus` to `completed` when the researcher is happy with the draft (Methods plan → Review checkbox). Plan step `objectiveIds` may include `project`, legacy `aim`, aim UUIDs, and objective UUIDs.

`workspaces.settings` may include `aims_objectives_signoff` (boolean) from Validate → Aim and objectives, `dataset_validation_not_required` (boolean, legacy all-files skip), and `dataset_validation_skip_ids` (paper id list) from Validate → Validate datasets. `study_design.samples` may include `validatedDatasetPaperId` (paper id) after Validate → datasets → **Use in Study design → Samples**.

`035_calendar_exceptions.sql` adds `user_calendar_events.recurrence_exceptions` (JSONB list of occurrence start timestamps skipped from a series).

`010_papers_workspace.sql` adds `workspace_id` FK on `papers`. Ingest and `/corpus` list filter by `workspace_id` when the active project is set.

`011_findings_summary_workspace.sql` adds `findings_summaries_by_workspace` (one summary row per project). API uses this table; legacy `findings_summaries` (per user) is unused by the app.

`012_extractions.sql` creates `extractions` — structured fields per paper:

| Column | Purpose |
|--------|---------|
| `paper_id`, `workspace_id`, `user_id` | FKs; `user_id` denormalised for simple RLS |
| `module`, `field` | Schema ids from `core/extraction/schemas/*.json` |
| `value`, `source_quote`, `source_page` | Extracted value and provenance |
| `status` | `auto`, `confirmed`, or `corrected` |
| `model_version` | LLM used for auto extraction |

Unique `(paper_id, module, field)`. CRUD via peggy-api only (`GET/PATCH /workspaces/{id}/extractions`, `GET /extraction-modules`). All extraction routes call `assert_workspace_owner` (same as other workspace-scoped reads/writes).

**Project export (no vectors):** `GET /workspaces/{workspace_id}/export` returns JSON (`format: peggy-project-export`, `version: 1`) with workspace row, `study_design`, paper metadata (literature + own findings), all `extractions` rows, and `findings_summary`. Used from the dashboard for supervisor review / backup.

**Transfer pack:** `GET /workspaces/{id}/transfer-pack` returns a ZIP (`manifest.json`, `chunks.json`, `files/{paper_id}/…`). `POST /workspaces/import-pack` recreates the project for the JWT user: new paper ids, files under the new owner path, Qdrant upsert of literature/findings/ethics **chunk texts** using the current embedder (hash on Render may differ from local sentence-transformers). Sample datasets restore files only. `023_papers_storage.sql` adds `papers.storage_key`, `original_filename`, `content_type`. Hosted files go in private Storage bucket `peggy-uploads`: literature at `{workspace_id}/{filename}`, ethics and sample datasets at `{workspace_id}/study_docs/{filename}` (same layout as a project folder in the Supabase dashboard). Solo mode uses the same relative paths under `UPLOAD_DIR`. Older `{user_id}/{workspace_id}/{paper_id}/{filename}` and `{workspace_id}/{paper_id}_{filename}` objects are copied onto the current path by `POST /corpus/migrate-files` (and on first `GET /corpus/{id}/file`). `DELETE /corpus/{id}` and `DELETE /corpus?source_type=literature` remove catalog rows, stored bytes, and Qdrant points.

`013_workspace_project_fields.sql` adds Figma-aligned project fields on `workspaces`:
- `resources JSONB`, `settings JSONB` (optional `research_field`, `starting_point`, `country_or_region`, `setting_type`, `population`, `peer_reviewed_only`; no extra columns), `enabled_modules JSONB`. Cohort extras (`studyType`, `dataTypes`, `setting`, `population`) live in `study_design.samples` JSON.
- `privacy_mode TEXT` (`strict` | `standard`; migration `024` maps `local_only` → `strict`, `hosted_allowed` → `standard`)
- optional `last_opened_at TIMESTAMPTZ` (project hub cards)

`014_objective_history.sql` creates `objective_history` (audit-ready objective edits), keyed by `(workspace_id, objective_id)` over time.

`015_papers_journal.sql` adds `papers.journal` for the Literature table.

`019_user_calendar_events.sql` creates `user_calendar_events` (user-owned; optional `workspace_id`; kinds include deadline, meeting, ethics_renewal, aim, objective, step). RLS `auth.uid() = user_id`.

`020_paper_journal.sql` adds `papers.notes` (text, default empty) and `papers.read_at` (timestamptz, nullable). Screening status stays a separate column.

`024_privacy_isolation.sql` is Phase 1 privacy. `025_evidence_metadata.sql` adds publication types, peer-review/preprint/retraction flags, paper `study_design` text (not workspace JSON), `full_text`, `abstract`, `url`, and optional workspace notices. `026_agent_proposals.sql` adds `agent_proposals` and `agent_sessions.workspace_id` / `expires_at`.

`027_user_llm_rls.sql` adds `user_llm_settings` (encrypted BYOK key, provider, optional daily cap). It enables RLS on `export_audit`, `ai_consent`, `agent_proposals`, and `user_llm_settings` (`auth.uid() = user_id`). It `REVOKE`s catalog tables from `anon`. Storage policies on `peggy-uploads` allow `authenticated` only when the first path segment is a `workspaces.id` they own. **RLS protects PostgREST / a leaked anon key.** peggy-api still uses `DATABASE_URL` (bypasses RLS); isolation there is JWT `sub` filters in `pg_catalog`.

RLS owner policies (`auth.uid() = user_id`) should stay on: papers, ingest_jobs, feedback_queue, agent_sessions, agent_messages, researcher_profiles, workspaces, github_connections, workflow_runs, study_design, findings_summaries, findings_summaries_by_workspace, extractions, objective_history, user_calendar_events, lab_book_entries, export_audit, ai_consent, agent_proposals, user_llm_settings, project_admin, compute_profiles, tool_mentions, analysis_routes, analysis_route_steps, analysis_runs.

`021_lab_book.sql` creates `lab_book_entries` (`category` progress|meeting|idea|methods|other, `body`, workspace + user). RLS owner via `user_id`. `028` adds `image_storage_key`, `image_filename`, `image_content_type` on lab book rows. `029` creates `project_admin` (one row per workspace; not study_design JSON). `030` adds JSON paper-id lists for registration, data-transfer, co-investigator, and funding PDFs. `031` adds `papers.guidance_role`. `032` adds `compute_profiles`. `033` adds `tool_mentions`, `analysis_routes`, `analysis_route_steps`. `034` adds `analysis_runs`. `035` adds `user_calendar_events.recurrence_exceptions`. RLS `auth.uid() = user_id`. Hosted: apply `035` in the Supabase SQL editor.

Analysis tool metadata is `study_design.analysisTool` nested in the `analysis_plan` JSON column (API still exposes top-level `analysisTool`). Allowlisted keys: `label`, `headers`, `columnRoles`, `columnTypes`, `aggregates` (array of column summaries), `adminColumns`, `lastSelector`, `sharedAt`, `cellThreshold`, `lastRunSummary`, `lastRegression`, `activeFunctionId`, `importedResults` (class D JSON from `export_for_peggy`). Confounder audit also lists coefficient names from `lastRegression` / `importedResults` as `importedCovariates` (not mixed into paper counts). Table **rows** and `fileName` are not stored (API 400 if `rows` sent). IndexedDB holds rows until Clear table or project delete. Samples Preview uses the same parsers. `024_privacy_isolation.sql` adds `workspaces.deleting`, `export_audit`, `ai_consent`, and unique paper keys per `(workspace_id, source_type, pmid/doi/title)`.

## Entity relationships (Postgres / SQLite)

```mermaid
erDiagram
  workspaces ||--o{ papers : contains
  workspaces ||--|| study_design : has
  workspaces ||--|| project_admin : has
  workspaces ||--o{ extractions : scopes
  workspaces ||--o| findings_summaries_by_workspace : summarizes
  workspaces ||--o{ lab_book_entries : records
  workspaces ||--o{ user_calendar_events : optional
  papers ||--o{ extractions : yields
  workspaces {
    uuid id PK
    uuid user_id FK
    jsonb objectives
    jsonb project_tasks
  }
  papers {
    bigint id PK
    uuid workspace_id FK
    uuid user_id FK
    text source_type
    text notes
    timestamptz read_at
    text peer_review_status
    boolean is_retracted
    text abstract
    text guidance_role
  }
  user_calendar_events {
    uuid id PK
    uuid user_id FK
    uuid workspace_id FK
    text kind
    timestamptz starts_at
  }
  lab_book_entries {
    uuid id PK
    uuid workspace_id FK
    uuid user_id FK
    text category
    text body
    text image_storage_key
  }
  extractions {
    bigint id PK
    bigint paper_id FK
    uuid workspace_id FK
    text module
    text field
    text status
  }
  study_design {
    uuid workspace_id PK
    jsonb methodsPlan
    jsonb objective_links
  }
  project_admin {
    uuid workspace_id PK
    uuid user_id FK
    date start_date
    jsonb grants
    jsonb funding_paper_ids
  }
```

**Backfill:** papers ingested before `010` have `workspace_id` NULL and will not appear in project-scoped lists until re-ingested or updated:

```sql
UPDATE papers p SET workspace_id = (
  SELECT w.id FROM workspaces w WHERE w.user_id = p.user_id ORDER BY w.created_at LIMIT 1
) WHERE p.workspace_id IS NULL;
```

## Qdrant user scoping

All upserts add `user_id` to chunk payloads. New ingests also store `paper_id` and optional `workspace_id`. Search accepts optional `workspace_id` (filters when present on payload). Delete paper purges matching Qdrant points. Existing vectors without `workspace_id` still match user-only queries — re-ingest per project for full isolation.

## Local vs production

| Environment | Database | Auth |
|-------------|----------|------|
| **Tests / smoke (`AUTH_REQUIRED=false`)** | SQLite temp file | Bypass (`dev-user`) |
| **Local full auth** | Supabase Postgres (`DATABASE_URL`) or SQLite | Supabase magic link |
| **Render API** | Supabase Postgres | Supabase Auth + JWT on API |

Vectors: [Qdrant Cloud](SCALE.md) via `QDRANT_URL` + `QDRANT_API_KEY`. See [SCALE.md](SCALE.md).

## Alternatives

| Provider | Use for | vs Supabase |
|----------|---------|-------------|
| **Neon** | Postgres only | Add Clerk/Auth0 separately |
| **Railway Postgres** | Co-locate with API | No auth/storage |
| **SQLite** | Local dev + CI | Not for multi-user prod |

**Recommendation:** Supabase Postgres + Auth for Peggy on Vercel.
