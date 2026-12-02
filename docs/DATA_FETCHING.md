# Data fetching

How the web app loads project data. App tables live in **peggy-api** (Postgres/SQLite). **Supabase is auth (and Storage for hosted files), not a browser data API.** Do not query catalog tables from the anon client.

NeighbourHub / axis-trader TanStack rules apply here, with that boundary.

## Stack

| Layer | Location |
|-------|----------|
| Query client | `apps/web/lib/queryClient.ts` |
| Tab-return recovery | `apps/web/lib/queryVisibilityRecovery.ts` |
| Server GET (cookie JWT) | `apps/web/lib/serverApi.ts` |
| Prefetch | `apps/web/lib/prefetchQueries.ts` + `PrefetchBoundary` |
| Query keys | `queryKeys` in `apps/web/lib/api.ts` |
| Session | `AuthSessionBridge`; token via `setAccessTokenProvider` |

## Current behaviour

| Layer | What we do |
|--------|------------|
| **Reads** | Server Component `PrefetchBoundary` on Dashboard, Study Design, Validate, Results, Setup, home, projects, analysis tool, journal, calendar, lab book, Ask/Chat, outputs, project admin. Client `useQuery` uses the same keys after hydrate. Mutations stay in the browser. |
| **Writes** | `useMutation` → `peggyApi` → targeted `invalidateQueries` / `setQueryData`. |
| **Query client** | `staleTime` 60s, `gcTime` 5m, `networkMode: 'always'`, `refetchOnWindowFocus: false`, `refetchOnReconnect: true`. |
| **Tab return** | `setupQueryVisibilityRecovery` — refetch **active** queries that are not fresh and not in flight. |
| **Auth** | Middleware + `@supabase/ssr` cookies. Server fetches use `getUser` then session access token. Solo local (`NEXT_PUBLIC_SOLO_LOCAL`) sends no Bearer token. Active project id is the `peggy_active_workspace_id` cookie (set with localStorage). |
| **Realtime** | None for catalog. Do not add Supabase Realtime on papers. |

## Principles

1. **Authority is the API.** JWT `sub` is `user_id`. RLS on catalog is for direct Supabase access; the product path is FastAPI.
2. **Fetch only the active view.** Extra keys (gap history, calendar events, lab book) are page-specific. Core prefetch is workspaces + study design + corpus for the cookie workspace.
3. **One round trip per page where practical.** Parallel `serverApiGet` on the server; dehydrate into TanStack Query.
4. **Cache, then invalidate by key.** Include `userId` or `workspaceId` in keys. Do not `invalidateQueries()` on `TOKEN_REFRESHED` or `SIGNED_IN` (that would drop the hydrate).
5. **Gate on auth + workspace id**, not UI flags. Hydrated cache still paints when `enabled` is false.
6. **Spinner only when there is no displayable data.**
7. **Timeouts/errors throw.** Do not turn a 4xx into an empty list without an error state.

## Troubleshooting

| Observation | Likely cause | Next check |
|-------------|--------------|------------|
| Empty Dashboard after refresh, then fills in | Prefetch failed (API down) or missing workspace cookie | Network to `/health`; `peggy_active_workspace_id` cookie |
| Spinner after tab switch | Query cancelled or `networkMode` online | Confirm `networkMode: 'always'`; visibility recovery registered |
| Storm of refetches on focus | `refetchOnWindowFocus` true or token refresh invalidates all | Defaults in `queryClient.ts`; `AuthSessionBridge` |
| 401 on server prefetch, 200 in browser | Cookie vs `getSession` | Middleware already ran `getUser`; server helper uses the same SSR client |

## Adding a page

1. Wrap the route (or section layout) in `PrefetchBoundary` (`extra` for page-specific keys).
2. Keep `useQuery` in the feature with the **same** `queryKey`.
3. Mutations stay client-side.
