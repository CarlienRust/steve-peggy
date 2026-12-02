import { dehydrate, type QueryClient } from "@tanstack/react-query";
import { queryKeys, type GapAnalysisRunSummary, type PaperRecord } from "@/lib/api";
import type { Workspace } from "@/lib/userProfile";
import type { StudyDesignData, ProjectAdminData } from "@/lib/studyDesign";
import { STALE_TIME_STATIC, makeQueryClient } from "@/lib/queryClient";
import {
  getActiveWorkspaceIdFromCookie,
  getServerUserId,
  serverApiGet,
} from "@/lib/serverApi";

async function safePrefetch(
  queryClient: QueryClient,
  options: {
    queryKey: readonly unknown[];
    queryFn: () => Promise<unknown>;
    staleTime?: number;
  }
) {
  try {
    await queryClient.prefetchQuery(options);
  } catch {
    /* Client query retries after hydrate. */
  }
}

export async function prefetchWorkspaceCore(queryClient: QueryClient = makeQueryClient()) {
  const userId = await getServerUserId();
  if (!userId) {
    return { queryClient, userId: null as string | null, workspaceId: null as string | null };
  }

  await safePrefetch(queryClient, {
    queryKey: queryKeys.workspaces(userId),
    queryFn: () => serverApiGet<{ workspaces: Workspace[]; count: number }>("/workspaces"),
  });

  const workspaceId = await getActiveWorkspaceIdFromCookie();
  if (!workspaceId) {
    return { queryClient, userId, workspaceId: null as string | null };
  }

  await Promise.all([
    safePrefetch(queryClient, {
      queryKey: ["study-design", workspaceId],
      queryFn: () => serverApiGet<{ study_design: StudyDesignData }>(`/workspaces/${workspaceId}/study-design`),
    }),
    safePrefetch(queryClient, {
      queryKey: queryKeys.corpus(undefined, workspaceId),
      queryFn: () =>
        serverApiGet<{ papers: PaperRecord[]; count: number }>(
          `/corpus?workspace_id=${encodeURIComponent(workspaceId)}`
        ),
    }),
  ]);

  return { queryClient, userId, workspaceId };
}

export type PrefetchExtra =
  | "dashboard"
  | "calendar"
  | "lab-book"
  | "project-admin"
  | "reading-journal";

export async function prefetchPageState(extra?: PrefetchExtra) {
  const { queryClient, userId, workspaceId } = await prefetchWorkspaceCore();
  if (!userId) {
    return dehydrate(queryClient);
  }

  if (extra === "dashboard") {
    await safePrefetch(queryClient, {
      queryKey: queryKeys.health,
      queryFn: () => serverApiGet<Record<string, unknown>>("/health"),
      staleTime: STALE_TIME_STATIC,
    });
    if (workspaceId) {
      await Promise.all([
        safePrefetch(queryClient, {
          queryKey: ["gap-history", workspaceId],
          queryFn: () =>
            serverApiGet<GapAnalysisRunSummary[]>(
              `/workflows/gap-analysis/history?workspace_id=${encodeURIComponent(workspaceId)}`
            ),
        }),
        safePrefetch(queryClient, {
          queryKey: ["validate-aim-history", workspaceId],
          queryFn: () =>
            serverApiGet<GapAnalysisRunSummary[]>(
              `/workflows/validate-aim/history?workspace_id=${encodeURIComponent(workspaceId)}`
            ),
        }),
      ]);
    }
  }

  if (extra === "calendar") {
    await safePrefetch(queryClient, {
      queryKey: queryKeys.calendar(undefined),
      queryFn: () => serverApiGet<{ events: unknown[]; count: number }>("/calendar/events"),
    });
  }

  if (extra === "reading-journal") {
    await safePrefetch(queryClient, {
      queryKey: queryKeys.corpus("literature", undefined),
      queryFn: () =>
        serverApiGet<{ papers: PaperRecord[]; count: number }>("/corpus?source_type=literature"),
    });
  }

  if (extra === "lab-book" && workspaceId) {
    await safePrefetch(queryClient, {
      queryKey: queryKeys.labBook(workspaceId),
      queryFn: () =>
        serverApiGet<{ entries: unknown[]; count: number }>(`/workspaces/${workspaceId}/lab-book`),
    });
  }

  if (extra === "project-admin" && workspaceId) {
    await Promise.all([
      safePrefetch(queryClient, {
        queryKey: queryKeys.projectAdmin(workspaceId),
        queryFn: () =>
          serverApiGet<{ project_admin: ProjectAdminData }>(`/workspaces/${workspaceId}/project-admin`),
      }),
      safePrefetch(queryClient, {
        queryKey: queryKeys.corpus("project_documents", workspaceId),
        queryFn: () =>
          serverApiGet<{ papers: PaperRecord[]; count: number }>(
            `/corpus?source_type=project_documents&workspace_id=${encodeURIComponent(workspaceId)}`
          ),
      }),
    ]);
  }

  return dehydrate(queryClient);
}
