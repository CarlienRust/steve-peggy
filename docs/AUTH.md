# Auth — Milestone 1 (implemented)

Each user sees only their own corpus, ingest jobs, agent sessions, and vector chunks. The API trusts JWT `sub` as `user_id` — never `client_id` from request bodies.

## Architecture

```mermaid
sequenceDiagram
  participant User
  participant Next as Next.js
  participant Supa as Supabase_Auth
  participant API as peggy-api
  participant DB as Postgres_or_SQLite
  participant Qdrant as Qdrant

  User->>Next: Sign in (email magic link)
  Next->>Supa: signInWithOtp
  Supa-->>Next: session JWT
  Next->>API: Authorization Bearer JWT
  API->>API: verify JWT (HS256 secret or ES256 JWKS)
  API->>DB: WHERE user_id = sub
  API->>Qdrant: filter payload user_id
```

## What is implemented

| Layer | Status |
|-------|--------|
| Supabase email magic link | Next.js `/login`, `/auth/callback`, `middleware.ts` |
| Supabase email + password | `/login` — password or magic link; register with password |
| Password reset | `/login/forgot-password` → email link → `/auth/update-password` |
| Optional TOTP MFA | Peggy AI settings → Add authenticator app. If a factor exists, password sign-in and magic-link callback require an aal2 code (`/login?mfa=1`). Enable MFA in Supabase: Authentication → MFA. Solo/`AUTH_REQUIRED=false` skips this. |
| Bearer token on API calls | `lib/api.ts` + `AuthSessionBridge` in `providers.tsx` |
| Server-side catalog reads | Cookie JWT via `serverApiGet`; see [DATA_FETCHING.md](DATA_FETCHING.md) |
| API JWT verification | `core/auth/jwt.py`, `core/auth/deps.py` |
| User-scoped catalog | `user_id` on all tables; SQLite fallback when `DATABASE_URL` unset |
| User-scoped Qdrant | `user_id` in payload + search/scroll filters |
| CORS | `CORS_ORIGINS` only (no `*` wildcard) |
| Tests | `AUTH_REQUIRED=false` in pytest; JWT unit tests |
| Profile / logout | `ResearcherProfile.tsx` → `supabase.auth.signOut()` |

## Milestone split

| Milestone | Where full Peggy runs | Vercel role |
|-----------|-------------------------|-------------|
| **1 (local)** | localhost (API `:8000`, Qdrant `:6333`, `npm run dev`) | Auth/login shell; solo local skips sign-in |
| **2 (hosted)** | Render API + Qdrant Cloud | Full app; Vercel `NEXT_PUBLIC_API_URL` = Render URL |

Vercel cannot call `localhost:8000`. Hosted use needs Render env from `.env.render.example` and Qdrant Cloud URL + API key.

## GitHub OAuth (optional)

Link a GitHub repo to a workspace for README and markdown doc sync. Tokens are stored server-side only (`github_connections` table); never exposed to the browser.

1. Create a GitHub OAuth App: **Settings → Developer settings → OAuth Apps**
2. **Authorization callback URL:** `http://localhost:8000/auth/github/callback` (or your API host)
3. Set `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_OAUTH_CALLBACK_URL`, `GITHUB_OAUTH_REDIRECT_WEB` on the API
4. Run migrations `004_workflow_runs.sql` and `005_workspace_github.sql` when using Postgres
5. In the web app: **Project details → Connect GitHub → pick repo → Sync documentation**

Scope: `repo` (read-only usage: list repos, fetch file contents).

## Local setup

1. Run migration in [Supabase SQL Editor](https://supabase.com/dashboard/project/lmaugorqwhdnotpcqnnf/sql): `services/peggy-api/migrations/001_supabase_initial.sql`
2. Enable **Email** provider (password + magic link). Under **Authentication → URL configuration**, set:
   - **Site URL:** your production URL (e.g. `https://peggy-ra.vercel.app`)
   - **Redirect URLs** (add both):
     - `http://localhost:3000/auth/callback`
     - `https://<your-vercel-domain>.vercel.app/auth/callback`
   
   If localhost is missing from Redirect URLs, magic links always open production even when you sign in from `localhost:3000`. **Password sign-in** avoids that for local dev.
3. Set env vars per [ENV.md](ENV.md)
4. Set `AUTH_REQUIRED=true` on the API when using real auth locally

## JWT algorithms (Supabase)

Supabase now issues **ES256** (asymmetric) tokens by default. Legacy projects may still use **HS256** with the JWT secret.

| Algorithm | API env required | Verification |
|-----------|------------------|--------------|
| ES256 / RS256 | `SUPABASE_URL` | JWKS at `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` |
| HS256 (legacy) | `SUPABASE_JWT_SECRET` | Shared secret from Settings → API |

If you see `Invalid token: The specified alg value is not allowed`, deploy the latest API (hybrid verifier) and ensure **`SUPABASE_URL`** is set on Render.

## Dev bypass

When `AUTH_REQUIRED=false` (default in pytest), the API uses a fixed `dev-user` id so existing tests and local smoke scripts work without tokens.

## Security checklist

- Never expose `SUPABASE_SERVICE_ROLE_KEY` or `SUPABASE_JWT_SECRET` in the browser or git.
- Use `NEXT_PUBLIC_SUPABASE_ANON_KEY` only in Next.js.
- Store LLM keys only on the API host (`PEGGY_SECRETS_KEY` + Fernet). Never in `apps/web` or GET JSON.
- Enable **Authentication → MFA** in the Supabase dashboard if researchers will enroll TOTP.

## Key files

```
apps/web/
  lib/supabase/client.ts
  lib/supabase/server.ts
  middleware.ts
  app/login/page.tsx
  app/login/forgot-password/page.tsx
  app/auth/callback/route.ts
  app/auth/update-password/page.tsx

services/peggy-api/
  core/auth/jwt.py
  core/auth/deps.py
  migrations/001_supabase_initial.sql
```
