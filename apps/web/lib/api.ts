import type { WorkspaceAim } from "@/lib/aims";
import type { WorkspaceObjective } from "@/lib/objectives";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

let accessTokenProvider: (() => Promise<string | null>) | null = null;

export function setAccessTokenProvider(fn: () => Promise<string | null>) {
  accessTokenProvider = fn;
}

async function authHeaders(contentType = "application/json"): Promise<HeadersInit> {
  const headers: Record<string, string> = {};
  if (contentType) {
    headers["Content-Type"] = contentType;
  }
  if (accessTokenProvider) {
    const token = await accessTokenProvider();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }
  return headers;
}

export type SourceCitation = {
  chunk_id: string;
  title: string;
  authors: string;
  year: string;
  excerpt: string;
  relevance_score: number;
  source_type: string;
  pmid?: string | null;
  peer_review_status?: string;
  publication_types?: string[];
  full_text?: boolean;
  is_retracted?: boolean;
};

export type ChatMode = "auto" | "chat" | "gap_analysis" | "compare";

export type ChatResponse = {
  mode: string;
  response: string;
  body?: Record<string, unknown> | null;
  sources: SourceCitation[];
  confidence: string;
  limitations: string[];
};

export type AgentStep = {
  step: number;
  type: string;
  tool?: string | null;
  summary: string;
};

export type AgentResponse = {
  answer: string;
  body?: Record<string, unknown> | null;
  sources: SourceCitation[];
  steps: AgentStep[];
  tools_used: string[];
  confidence: string;
  limitations: string[];
  truncated: boolean;
  session_id: string;
};

export type AgentStreamEvent = {
  type: "step_start" | "tool_call" | "tool_result" | "final" | "error";
  step?: number;
  tool?: string;
  summary?: string;
  message?: string;
  arguments?: Record<string, unknown>;
  error?: string | null;
  response?: AgentResponse;
};

export type UploadResponse = {
  status: string;
  chunks?: number;
  paper_id?: number;
  message?: string;
  filename?: string;
  title?: string;
};

export type WorkflowResponse = {
  body: Record<string, unknown>;
  sources: SourceCitation[];
  confidence: string;
  limitations: string[];
};

export type ResearcherProfile = {
  user_id?: string;
  researcher_id: string;
  title: string;
  name: string;
  surname: string;
  email: string;
  research_focus: string;
  research_type: string;
  display_name: string;
  orcid?: string;
};

export type Workspace = {
  id: string;
  user_id?: string;
  title: string;
  aim: string;
  aims?: WorkspaceAim[];
  objectives: WorkspaceObjective[];
  resources?: Record<string, unknown>;
  settings?: Record<string, unknown>;
  enabled_modules?: string[];
  privacy_mode?: "strict" | "standard" | "local_only" | "hosted_allowed";
  last_opened_at?: string | null;
  github_repo_owner?: string | null;
  github_repo_name?: string | null;
  github_repo_url?: string | null;
  github_default_branch?: string | null;
  github_last_synced_at?: string | null;
};

export type ExtractionFieldDef = {
  id: string;
  label: string;
  type: string;
  description: string;
};

export type ExtractionModuleDef = {
  id: string;
  version: string;
  label: string;
  description: string;
  fields: ExtractionFieldDef[];
};

export type ExtractionRecord = {
  id: number;
  paper_id: number;
  workspace_id: string;
  module: string;
  field: string;
  value: string | null;
  source_quote: string | null;
  source_page: number | null;
  status: "auto" | "confirmed" | "corrected";
  model_version: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type GapAnalysisRunSummary = {
  id: string;
  workspace_id: string;
  query: string;
  confidence: string;
  created_at: string;
};

export type GapAnalysisRunDetail = WorkflowResponse & {
  id: string;
  workspace_id: string;
  query: string;
  source_types: string[];
  created_at: string;
};

export type GitHubRepo = {
  owner: string;
  name: string;
  full_name: string;
  html_url: string;
  default_branch: string;
  private: boolean;
};

export type TierLimits = {
  embedding_backend: string;
  max_papers_per_user: number;
  max_workspaces_per_user: number;
  max_pmids_per_ingest: number;
  max_discover_results: number;
  max_upload_bytes: number;
  max_text_query_len: number;
  max_agent_steps: number;
  rate_limits_per_hour: {
    chat: number;
    agent: number;
    ingest: number;
    discover: number;
    workflow: number;
  };
  llm?: {
    provider: string;
    model: string;
    free_tier?: boolean;
    notice?: string;
    gemini_tier?: string;
    training_opt_out?: {
      code: string;
      hosted: boolean;
      message: string;
    };
  };
};

export type RateLimitBucket = {
  action: string;
  used: number;
  limit: number;
  remaining: number;
  resets_at: string;
  window_sec: number;
};

export type UserUsage = {
  chat: RateLimitBucket;
  agent: RateLimitBucket;
  max_text_query_len: number;
};

type ApiErrorDetail = {
  code?: string;
  action?: string;
  limit?: number;
  used?: number;
  remaining?: number;
  resets_at?: string;
  length?: number;
  message?: string;
};

export class PeggyApiError extends Error {
  status: number;
  code?: string;
  resetsAt?: string;
  retryAfter?: number;

  constructor(status: number, message: string, detail?: ApiErrorDetail, retryAfter?: number) {
    super(message);
    this.name = "PeggyApiError";
    this.status = status;
    this.code = detail?.code;
    this.resetsAt = detail?.resets_at;
    this.retryAfter = retryAfter;
  }
}

function parseApiErrorDetail(raw: string): ApiErrorDetail | undefined {
  try {
    const parsed = JSON.parse(raw) as { detail?: ApiErrorDetail | string };
    if (parsed.detail && typeof parsed.detail === "object") {
      return parsed.detail;
    }
  } catch {
    /* plain text error */
  }
  return undefined;
}

export async function throwApiError(res: Response, text: string): Promise<never> {
  const detail = parseApiErrorDetail(text);
  const retryAfterHeader = res.headers.get("Retry-After");
  const retryAfter = retryAfterHeader ? Number(retryAfterHeader) : undefined;
  let message = text || res.statusText;
  if (detail?.message) {
    message = detail.message;
  } else {
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (typeof parsed.detail === "string") {
        message = parsed.detail;
      }
    } catch {
      /* keep text */
    }
  }
  throw new PeggyApiError(res.status, message, detail, Number.isFinite(retryAfter) ? retryAfter : undefined);
}

export function formatResetsAt(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

export function formatApiError(err: unknown): string {
  if (err instanceof PeggyApiError) {
    if (err.resetsAt) {
      return `${err.message} Resets ${formatResetsAt(err.resetsAt)}.`;
    }
    return err.message;
  }
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = await authHeaders();
  const send = () =>
    fetch(`${API_URL}${path}`, {
      ...init,
      headers: { ...headers, ...init?.headers },
    });
  let res = await send();
  const method = (init?.method || "GET").toUpperCase();
  if (res.status === 503 && method === "GET") {
    await new Promise((r) => setTimeout(r, 1500));
    res = await send();
  }
  if (!res.ok) {
    const text = await res.text();
    await throwApiError(res, text);
  }
  return res.json() as Promise<T>;
}

export type PaperRecord = {
  id?: number;
  title?: string;
  source_type?: string;
  pmid?: string;
  doi?: string;
  authors?: string;
  year?: string;
  journal?: string;
  screening_status?: "to_read" | "included" | "excluded";
  notes?: string;
  read_at?: string | null;
  workspace_id?: string | null;
  ingested_at?: string;
  status?: "not_extracted" | "needs_review" | "reviewed";
  extraction_review_status?: "not_extracted" | "needs_review" | "reviewed";
  extraction_count?: number;
  auto_extraction_count?: number;
  storage_key?: string | null;
  original_filename?: string | null;
  content_type?: string | null;
  peer_review_status?: string;
  publication_types?: string[] | string;
  is_preprint?: boolean;
  is_retracted?: boolean;
  abstract?: string;
  url?: string;
  full_text?: boolean;
  study_design?: string;
  guidance_role?: "" | "sop" | "required_method";
};

export type CalendarEventKind =
  | "deadline"
  | "meeting"
  | "check_in"
  | "ethics_renewal"
  | "conference"
  | "grant"
  | "step"
  | "aim"
  | "objective"
  | "other";

export type CalendarEvent = {
  id: string;
  user_id?: string;
  workspace_id?: string | null;
  title: string;
  kind: CalendarEventKind;
  starts_at: string;
  ends_at?: string | null;
  notes?: string;
  source_type?: string | null;
  source_id?: string | null;
  recurrence?: "none" | "weekly" | "monthly" | "yearly";
  recurrence_until?: string | null;
  recurrence_exceptions?: string[];
  occurrence_index?: number;
  series_starts_at?: string;
  occurrence_starts_at?: string;
  created_at?: string;
  updated_at?: string;
};

export type LabBookCategory = "progress" | "meeting" | "idea" | "methods" | "other";

export type LabBookEntry = {
  id: string;
  workspace_id: string;
  user_id?: string;
  category: LabBookCategory;
  body: string;
  image_storage_key?: string | null;
  image_filename?: string | null;
  image_content_type?: string | null;
  created_at?: string;
  updated_at?: string;
};

export type DiscoveryCandidate = {
  title: string;
  abstract: string;
  doi?: string | null;
  pmid?: string | null;
  year?: number | null;
  source: "pubmed" | "europe_pmc" | "openalex";
  relevance_score?: number | null;
  already_in_corpus: boolean;
};

export type DiscoveryResponse = {
  query_used: string;
  queries_tried: string[];
  candidates: DiscoveryCandidate[];
  total_found: number;
  total_after_dedup: number;
};

export const peggyApi = {
  health: () =>
    apiFetch<{
      status: string;
      qdrant: boolean;
      llm_provider: string;
      llm_configured: boolean;
      llm_reachable?: boolean;
      ollama_reachable?: boolean | null;
      embeddings?: string;
      embedding_backend?: string;
      gemini_tier?: string;
      database?: boolean;
      storage?: boolean;
      limits?: TierLimits;
    }>("/health"),

  limits: () => apiFetch<TierLimits>("/limits"),

  usage: () => apiFetch<UserUsage>("/usage"),

  ingestPubmed: (body: {
    pmids?: string[];
    dois?: string[];
    search_query?: string;
    source_type?: string;
    workspaceId?: string;
  }) =>
    apiFetch<{ job_id: string; status: string }>("/ingest/pubmed", {
      method: "POST",
      body: JSON.stringify({
        pmids: body.pmids,
        dois: body.dois,
        search_query: body.search_query,
        source_type: body.source_type,
        workspace_id: body.workspaceId ?? null,
      }),
    }),

  getJob: (jobId: string) => apiFetch<{ job_id: string; status: string; result?: unknown; error?: string }>(`/ingest/jobs/${jobId}`),

  listCorpus: (sourceType?: string, workspaceId?: string) => {
    const params = new URLSearchParams();
    if (sourceType) params.set("source_type", sourceType);
    if (workspaceId) params.set("workspace_id", workspaceId);
    const q = params.toString() ? `?${params.toString()}` : "";
    return apiFetch<{ papers: PaperRecord[]; count: number }>(`/corpus${q}`);
  },

  getPaper: (id: number) => apiFetch<PaperRecord>(`/corpus/${id}`),

  getPaperText: (id: number) =>
    apiFetch<{ paper_id: number; title: string; text: string }>(`/corpus/${id}/text`),

  getPaperFile: async (id: number) => {
    const headers = await authHeaders("");
    const res = await fetch(`${API_URL}/corpus/${id}/file`, { headers });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const star = /filename\*=UTF-8''([^;]+)/i.exec(disp);
    const plain = /filename="?([^";]+)"?/i.exec(disp);
    const name = decodeURIComponent(star?.[1] || plain?.[1] || `paper-${id}`);
    let type = blob.type || res.headers.get("Content-Type") || "application/octet-stream";
    if ((type === "application/octet-stream" || !type.includes("/")) && name.toLowerCase().endsWith(".pdf")) {
      type = "application/pdf";
    }
    return new File([blob], name, { type });
  },

  discoverSuggestions: (workspaceId?: string) => {
    const q = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return apiFetch<{ suggestions: string[] }>(`/discover/suggestions${q}`);
  },

  discover: (options?: {
    topic?: string;
    workspaceId?: string;
    maxResults?: number;
    offset?: number;
  }) =>
    apiFetch<DiscoveryResponse>("/discover", {
      method: "POST",
      body: JSON.stringify({
        topic: options?.topic ?? null,
        workspace_id: options?.workspaceId ?? null,
        max_results: options?.maxResults ?? 50,
        offset: options?.offset ?? 0,
      }),
    }),

  updatePaper: (id: number, data: Partial<PaperRecord>) =>
    apiFetch<PaperRecord>(`/corpus/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  listCalendarEvents: (workspaceId?: string) => {
    const q = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return apiFetch<{ events: CalendarEvent[]; count: number }>(`/calendar/events${q}`);
  },

  createCalendarEvent: (body: {
    title: string;
    kind?: CalendarEventKind;
    starts_at: string;
    ends_at?: string | null;
    notes?: string;
    workspace_id?: string | null;
    source_type?: string | null;
    source_id?: string | null;
    recurrence?: "none" | "weekly" | "monthly" | "yearly";
    recurrence_until?: string | null;
  }) => apiFetch<CalendarEvent>("/calendar/events", { method: "POST", body: JSON.stringify(body) }),

  updateCalendarEvent: (
    id: string,
    body: Partial<CalendarEvent> & { scope?: "series" | "occurrence"; occurrence_starts_at?: string }
  ) => apiFetch<CalendarEvent>(`/calendar/events/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  deleteCalendarEvent: (id: string, opts?: { scope?: "series" | "occurrence"; occurrenceStartsAt?: string }) => {
    const params = new URLSearchParams();
    if (opts?.scope) params.set("scope", opts.scope);
    if (opts?.occurrenceStartsAt) params.set("occurrence_starts_at", opts.occurrenceStartsAt);
    const q = params.toString() ? `?${params.toString()}` : "";
    return apiFetch<{ status: string; id: string }>(`/calendar/events/${id}${q}`, { method: "DELETE" });
  },

  listLabBook: (workspaceId: string) =>
    apiFetch<{ entries: LabBookEntry[]; count: number }>(`/workspaces/${workspaceId}/lab-book`),

  createLabBookEntry: (workspaceId: string, body: { category?: LabBookCategory; body: string }) =>
    apiFetch<LabBookEntry>(`/workspaces/${workspaceId}/lab-book`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateLabBookEntry: (
    workspaceId: string,
    entryId: string,
    body: Partial<{ category: LabBookCategory; body: string }>
  ) =>
    apiFetch<LabBookEntry>(`/workspaces/${workspaceId}/lab-book/${entryId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteLabBookEntry: (workspaceId: string, entryId: string) =>
    apiFetch<{ status: string; id: string }>(`/workspaces/${workspaceId}/lab-book/${entryId}`, {
      method: "DELETE",
    }),

  createLabBookImage: async (
    workspaceId: string,
    file: File,
    options?: { category?: LabBookCategory; body?: string }
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", options?.category ?? "progress");
    form.append("body", options?.body ?? "");
    const headers = await authHeaders("");
    delete (headers as Record<string, string>)["Content-Type"];
    const res = await fetch(`${API_URL}/workspaces/${workspaceId}/lab-book/image`, {
      method: "POST",
      headers,
      body: form,
    });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    return res.json() as Promise<LabBookEntry>;
  },

  getLabBookFile: async (workspaceId: string, entryId: string) => {
    const headers = await authHeaders("");
    const res = await fetch(`${API_URL}/workspaces/${workspaceId}/lab-book/${entryId}/file`, { headers });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    const blob = await res.blob();
    return new File([blob], "lab-book-image", { type: blob.type || "application/octet-stream" });
  },

  deletePaper: (id: number) =>
    apiFetch<{ status: string; paper_id: number; vectors_purged: boolean }>(`/corpus/${id}`, {
      method: "DELETE",
    }),

  migrateCorpusFiles: (workspaceId?: string) => {
    const q = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return apiFetch<{ status: string; moved: number; unchanged: number; missing: number; count: number }>(
      `/corpus/migrate-files${q}`,
      { method: "POST" }
    );
  },

  deleteLiterature: (workspaceId?: string) => {
    const params = new URLSearchParams({ source_type: "literature" });
    if (workspaceId) params.set("workspace_id", workspaceId);
    return apiFetch<{ status: string; deleted: number; vectors_removed: number }>(`/corpus?${params.toString()}`, {
      method: "DELETE",
    });
  },

  listWorkspacePapersSummary: (workspaceId: string, params?: { screeningStatus?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.screeningStatus) qs.set("screening_status", params.screeningStatus);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<{
      papers: PaperRecord[];
      count: number;
      screening_counts: { all: number; to_read: number; included: number; excluded: number };
    }>(`/workspaces/${workspaceId}/papers/summary${suffix}`);
  },

  getWorkspaceCoverage: (
    workspaceId: string,
    params: { dimension: string; dimension2?: string }
  ) => {
    const qs = new URLSearchParams();
    qs.set("dimension", params.dimension);
    if (params.dimension2) qs.set("dimension2", params.dimension2);
    return apiFetch<{
      dimension: { module: string; field: string };
      dimension2: { module: string; field: string } | null;
      cells: Array<{ value: string; value2?: string; paper_count: number }>;
    }>(`/workspaces/${workspaceId}/coverage?${qs.toString()}`);
  },

  chat: (query: string, options?: { sourceTypes?: string[]; mode?: ChatMode; workspaceId?: string }) =>
    apiFetch<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({
        query,
        mode: options?.mode ?? "auto",
        source_types: options?.sourceTypes,
        workspace_id: options?.workspaceId ?? null,
      }),
    }),

  agentRun: (
    query: string,
    options: { sessionId: string; sourceTypes?: string[]; mode?: ChatMode; workspaceId?: string }
  ) =>
    apiFetch<AgentResponse>("/agent/run", {
      method: "POST",
      body: JSON.stringify({
        query,
        session_id: options.sessionId,
        mode: options.mode ?? "auto",
        source_types: options.sourceTypes,
        workspace_id: options.workspaceId ?? null,
      }),
    }),

  agentStream: async function* (
    query: string,
    options: {
      sessionId: string;
      sourceTypes?: string[];
      mode?: ChatMode;
      workspaceId?: string;
      signal?: AbortSignal;
    }
  ): AsyncGenerator<AgentStreamEvent> {
    const headers = await authHeaders();
    const res = await fetch(`${API_URL}/agent/stream`, {
      method: "POST",
      headers,
      signal: options.signal,
      body: JSON.stringify({
        query,
        session_id: options.sessionId,
        mode: options.mode ?? "auto",
        source_types: options.sourceTypes,
        workspace_id: options.workspaceId ?? null,
      }),
    });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    const reader = res.body?.getReader();
    if (!reader) throw new Error("No response body");
    const decoder = new TextDecoder();
    let buffer = "";
    let sawFinal = false;
    let sawError = false;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (line.startsWith("data: ")) {
          try {
            const event = JSON.parse(line.slice(6)) as AgentStreamEvent;
            if (event.type === "final") sawFinal = true;
            if (event.type === "error") sawError = true;
            yield event;
          } catch {
            /* skip malformed */
          }
        }
      }
    }
    if (!sawFinal && !sawError) {
      throw new Error("Agent stream ended without a response. The language model may be unavailable — try again shortly.");
    }
  },

  gapAnalysis: (
    query: string,
    options?: { sourceTypes?: string[]; workspaceId?: string; abstractsOnly?: boolean }
  ) =>
    apiFetch<WorkflowResponse>("/workflows/gap-analysis", {
      method: "POST",
      body: JSON.stringify({
        query,
        source_types: options?.sourceTypes,
        workspace_id: options?.workspaceId ?? null,
        abstracts_only: options?.abstractsOnly ?? false,
      }),
    }),

  gapAnalysisHistory: (workspaceId: string) =>
    apiFetch<GapAnalysisRunSummary[]>(
      `/workflows/gap-analysis/history?workspace_id=${encodeURIComponent(workspaceId)}`
    ),

  gapAnalysisRun: (runId: string) =>
    apiFetch<GapAnalysisRunDetail>(`/workflows/gap-analysis/${encodeURIComponent(runId)}`),

  deleteGapAnalysisRun: (runId: string) =>
    apiFetch<{ deleted: boolean }>(`/workflows/gap-analysis/${encodeURIComponent(runId)}`, { method: "DELETE" }),

  clearGapAnalysisHistory: (workspaceId: string) =>
    apiFetch<{ deleted: number }>(
      `/workflows/gap-analysis/history?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: "DELETE" }
    ),

  ingestFromCitations: (body: {
    workspaceId: string;
    sources: SourceCitation[];
    fallbackTopic?: string;
  }) =>
    apiFetch<{ job_id: string; status: string; pmid_count?: number }>("/ingest/citations", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: body.workspaceId,
        sources: body.sources,
        fallback_topic: body.fallbackTopic ?? null,
      }),
    }),

  conferenceAbstract: (workspaceId: string, minWords: number) =>
    apiFetch<WorkflowResponse>("/workflows/conference-abstract", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, min_words: minWords }),
    }),

  validateAim: (workspaceId: string) =>
    apiFetch<WorkflowResponse>("/workflows/validate-aim", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId }),
    }),

  validateAimHistory: (workspaceId: string) =>
    apiFetch<GapAnalysisRunSummary[]>(
      `/workflows/validate-aim/history?workspace_id=${encodeURIComponent(workspaceId)}`
    ),

  validateAimRun: (runId: string) =>
    apiFetch<GapAnalysisRunDetail>(`/workflows/validate-aim/${encodeURIComponent(runId)}`),

  githubConnection: () =>
    apiFetch<{ connected: boolean; github_username?: string; connected_at?: string }>("/github/connection"),

  githubLoginUrl: () => apiFetch<{ authorize_url: string }>("/auth/github/login"),

  githubDisconnect: () =>
    apiFetch<{ status: string }>("/github/connection", { method: "DELETE" }),

  githubRepos: () => apiFetch<{ repos: GitHubRepo[] }>("/github/repos"),

  linkWorkspaceGithub: (
    workspaceId: string,
    body: { owner: string; name: string; default_branch?: string }
  ) =>
    apiFetch<Workspace>(`/workspaces/${workspaceId}/github`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  unlinkWorkspaceGithub: (workspaceId: string) =>
    apiFetch<Workspace>(`/workspaces/${workspaceId}/github`, { method: "DELETE" }),

  syncWorkspaceGithub: (workspaceId: string) =>
    apiFetch<{ ingested: string[]; skipped: string[]; synced_at: string }>(
      `/workspaces/${workspaceId}/github/sync`,
      { method: "POST" }
    ),

  compare: (
    finding: string,
    options?: { sourceTypes?: string[]; workspaceId?: string; includeLive?: boolean }
  ) =>
    apiFetch<WorkflowResponse>("/workflows/compare", {
      method: "POST",
      body: JSON.stringify({
        finding,
        source_types: options?.sourceTypes ?? ["literature", "own_findings"],
        workspace_id: options?.workspaceId ?? null,
        include_live: options?.includeLive ?? false,
      }),
    }),

  futureDesign: (gapSummary: string, constraints: string) =>
    apiFetch<WorkflowResponse>("/workflows/future-design", {
      method: "POST",
      body: JSON.stringify({ gap_summary: gapSummary, constraints }),
    }),

  uploadFindings: (data: {
    title: string;
    narrative?: string;
    findings?: unknown[];
    cohort?: string;
    workspaceId?: string;
  }) =>
    apiFetch<UploadResponse>("/ingest/findings", {
      method: "POST",
      body: JSON.stringify({
        title: data.title,
        narrative: data.narrative,
        findings: data.findings,
        cohort: data.cohort,
        workspace_id: data.workspaceId ?? null,
      }),
    }),

  uploadDocument: async (
    file: File,
    options?: {
      title?: string;
      sourceType?: "literature" | "own_findings" | "sample_datasets" | "ethics_documents" | "project_documents";
      workspaceId?: string;
    }
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("title", options?.title ?? file.name.replace(/\.(pdf|html|htm)$/i, ""));
    form.append("source_type", options?.sourceType ?? "literature");
    if (options?.workspaceId) form.append("workspace_id", options.workspaceId);
    const headers = await authHeaders("");
    delete (headers as Record<string, string>)["Content-Type"];
    const res = await fetch(`${API_URL}/ingest/upload`, { method: "POST", headers, body: form });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    return res.json() as Promise<UploadResponse>;
  },

  getProfile: () => apiFetch<ResearcherProfile>("/profile"),

  getProfileOptional: async (): Promise<ResearcherProfile | null> => {
    const headers = await authHeaders();
    const res = await fetch(`${API_URL}/profile`, { headers });
    if (res.status === 404) return null;
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    return res.json() as Promise<ResearcherProfile>;
  },

  getLlmSettings: () =>
    apiFetch<{
      provider: string;
      has_key: boolean;
      key_last4: string | null;
      daily_token_cap: number | null;
      training_opt_out_acknowledged: boolean;
      platform_token_cap: number;
    }>("/profile/llm-settings"),

  putLlmSettings: (body: {
    provider: string;
    api_key?: string;
    daily_token_cap?: number | null;
    training_opt_out_acknowledged?: boolean;
    clear_key?: boolean;
  }) => apiFetch("/profile/llm-settings", { method: "PUT", body: JSON.stringify(body) }),

  upsertProfile: (body: {
    title: string;
    name: string;
    surname: string;
    email: string;
    research_focus: string;
    research_type: string;
    orcid?: string;
  }) => apiFetch<ResearcherProfile>("/profile", { method: "PUT", body: JSON.stringify(body) }),

  listWorkspaces: () =>
    apiFetch<{ workspaces: Workspace[]; count: number }>("/workspaces"),

  createWorkspace: (body: {
    title: string;
    aim?: string;
    aims?: WorkspaceAim[];
    objectives?: WorkspaceObjective[];
    resources?: Record<string, unknown>;
    settings?: Record<string, unknown>;
    enabled_modules?: string[];
    privacy_mode?: "strict" | "standard" | "local_only" | "hosted_allowed";
    last_opened_at?: string | null;
  }) =>
    apiFetch<Workspace>("/workspaces", { method: "POST", body: JSON.stringify(body) }),

  ideaFromResources: (workspaceId: string) =>
    apiFetch<WorkflowResponse>("/workflows/idea-from-resources", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId }),
    }),

  setupSuggestions: (workspaceId: string, ideaDescription?: string) =>
    apiFetch<WorkflowResponse>("/workflows/setup-suggestions", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        idea_description: ideaDescription?.trim() || undefined,
      }),
    }),

  validateDataset: (
    workspaceId: string,
    body: {
      fileLabel: string;
      fileType: string;
      headers: string[];
      rowCount: number;
      columnStats: { name: string; inferredType: string; missingPct: number }[];
      expectations?: string;
      expectedFileFormat?: string;
      requiredVariables?: string;
    }
  ) =>
    apiFetch<WorkflowResponse>("/workflows/validate-dataset", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        file_label: body.fileLabel,
        file_type: body.fileType,
        headers: body.headers,
        row_count: body.rowCount,
        column_stats: body.columnStats,
        expectations: body.expectations ?? "",
        expected_file_format: body.expectedFileFormat ?? "",
        required_variables: body.requiredVariables ?? "",
      }),
    }),

  getConfounderAudit: (workspaceId: string) =>
    apiFetch<{ items: { covariate: string; papers: number }[]; importedCovariates?: string[] }>(
      `/workspaces/${workspaceId}/confounder-audit`
    ),

  getComputeProfile: (workspaceId: string) =>
    apiFetch<{ id?: string | null; label?: string; profile?: Record<string, unknown> }>(
      `/workspaces/${workspaceId}/compute-profile`
    ),

  putComputeProfile: (workspaceId: string, body: { label: string; profile: Record<string, unknown> }) =>
    apiFetch<{ id?: string; label?: string; profile?: Record<string, unknown> }>(
      `/workspaces/${workspaceId}/compute-profile`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  getAnalysisRoute: (workspaceId: string) =>
    apiFetch<{ route: Record<string, unknown> | null }>(`/workspaces/${workspaceId}/analysis-route`),

  buildAnalysisRoute: (workspaceId: string, functionId: string) =>
    apiFetch<{ route: Record<string, unknown> }>(`/workspaces/${workspaceId}/analysis-route/build`, {
      method: "POST",
      body: JSON.stringify({ function_id: functionId }),
    }),

  listAnalysisRuns: (workspaceId: string) =>
    apiFetch<{ runs: Record<string, unknown>[] }>(`/workspaces/${workspaceId}/analysis-runs`),

  createAnalysisRun: (workspaceId: string, body: Record<string, unknown>) =>
    apiFetch<Record<string, unknown>>(`/workspaces/${workspaceId}/analysis-runs`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  shareDatasetSummary: (
    workspaceId: string,
    body: { label: string; headers: string[]; columnRoles: Record<string, string>; aggregates: unknown }
  ) =>
    apiFetch<WorkflowResponse>("/workflows/dataset-summary", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, ...body }),
    }),

  listAgentProposals: (workspaceId: string) =>
    apiFetch<{ proposals: { id: string; kind: string; payload: Record<string, unknown>; status: string }[] }>(
      `/agent/proposals?workspace_id=${encodeURIComponent(workspaceId)}`
    ),

  acceptAgentProposal: (id: string) => apiFetch<Record<string, unknown>>(`/agent/proposals/${id}/accept`, { method: "POST" }),
  dismissAgentProposal: (id: string) => apiFetch<Record<string, unknown>>(`/agent/proposals/${id}/dismiss`, { method: "POST" }),

  updateWorkspace: (
    id: string,
    body: Partial<{
      title: string;
      aim: string;
      aims: WorkspaceAim[];
      objectives: WorkspaceObjective[];
      resources: Record<string, unknown>;
      settings: Record<string, unknown>;
      enabled_modules: string[];
      privacy_mode: "strict" | "standard" | "local_only" | "hosted_allowed";
      last_opened_at: string | null;
      objective_history_reason: string;
      objective_history_actor: "user" | "peggy";
    }>
  ) =>
    apiFetch<Workspace>(`/workspaces/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  getSetupChecks: () =>
    apiFetch<{ checks: { id: string; label: string; status: string; detail: string; fixCommand: string }[]; count: number }>(
      "/setup/checks"
    ),

  deleteWorkspace: (id: string) =>
    apiFetch<{ status: string; id: string }>(`/workspaces/${id}`, { method: "DELETE" }),

  exportWorkspace: (workspaceId: string) =>
    apiFetch<{
      format: string;
      version: number;
      exported_at: string;
      workspace: Workspace;
      study_design: Record<string, unknown>;
      papers: { literature: PaperRecord[]; own_findings: PaperRecord[] };
      extractions: unknown[];
      findings_summary: Record<string, unknown> | null;
    }>(`/workspaces/${workspaceId}/export`),

  downloadTransferPack: async (workspaceId: string) => {
    const headers = await authHeaders("");
    const res = await fetch(`${API_URL}/workspaces/${workspaceId}/transfer-pack`, { headers });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const match = /filename="?([^";]+)"?/i.exec(disp);
    return { blob, filename: match?.[1] || "peggy-transfer.zip" };
  },

  importTransferPack: async (file: File) => {
    const headers = await authHeaders("");
    const body = new FormData();
    body.append("file", file);
    const res = await fetch(`${API_URL}/workspaces/import-pack`, { method: "POST", headers, body });
    if (!res.ok) {
      const text = await res.text();
      await throwApiError(res, text);
    }
    return res.json() as Promise<{ workspace: Workspace; papers_imported: number }>;
  },

  getStudyDesign: (workspaceId: string) =>
    apiFetch<{ study_design: import("@/lib/studyDesign").StudyDesignData }>(
      `/workspaces/${workspaceId}/study-design`
    ),

  getProjectAdmin: (workspaceId: string) =>
    apiFetch<{ project_admin: import("@/lib/studyDesign").ProjectAdminData }>(
      `/workspaces/${workspaceId}/project-admin`
    ),

  putProjectAdmin: (workspaceId: string, body: import("@/lib/studyDesign").ProjectAdminData) =>
    apiFetch<{ project_admin: import("@/lib/studyDesign").ProjectAdminData }>(
      `/workspaces/${workspaceId}/project-admin`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  patchStudyDesign: (workspaceId: string, patch: Partial<import("@/lib/studyDesign").StudyDesignData>) =>
    apiFetch<{ study_design: import("@/lib/studyDesign").StudyDesignData }>(
      `/workspaces/${workspaceId}/study-design`,
      { method: "PATCH", body: JSON.stringify(patch) }
    ),

  ethicsGuidance: (workspaceId: string, question?: string) =>
    apiFetch<WorkflowResponse>("/workflows/study-design/ethics-guidance", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, question: question ?? "" }),
    }),

  methodsPlan: (body: {
    workspaceId: string;
    mode: "review" | "suggest";
    userPlan?: string;
    budget?: string;
    tools?: string;
  }) =>
    apiFetch<WorkflowResponse>("/workflows/study-design/methods-plan", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: body.workspaceId,
        mode: body.mode,
        user_plan: body.userPlan ?? "",
        budget: body.budget ?? "",
        tools: body.tools ?? "",
      }),
    }),

  studyProposal: (workspaceId: string, focusNotes?: string) =>
    apiFetch<WorkflowResponse>("/workflows/study-design/proposal", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        focus_notes: focusNotes ?? "",
      }),
    }),

  analysisPlan: (body: {
    workspaceId: string;
    mode: "review" | "suggest";
    userPlan?: string;
    budget?: string;
    tools?: string;
    outcomeTypes?: string;
    covariates?: string;
    analysisMethod?: string;
    adhocTests?: string;
  }) =>
    apiFetch<WorkflowResponse>("/workflows/study-design/analysis-plan", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: body.workspaceId,
        mode: body.mode,
        user_plan: body.userPlan ?? "",
        budget: body.budget ?? "",
        tools: body.tools ?? "",
        outcome_types: body.outcomeTypes ?? "",
        covariates: body.covariates ?? "",
        analysis_method: body.analysisMethod ?? "",
        adhoc_tests: body.adhocTests ?? "",
      }),
    }),

  listAiEvents: (limit = 100) =>
    apiFetch<{
      events: Array<{
        id: string;
        created_at?: string;
        kind?: string;
        action?: string;
        char_count?: number;
        saved?: boolean;
        saved_to?: string | null;
      }>;
      count: number;
    }>(`/account/ai-events?limit=${limit}`),

  getFindingsSummary: (workspaceId: string) =>
    apiFetch<{
      summary: string;
      points: string[];
      source_count: number;
      updated_at: string | null;
    }>(`/workflows/findings-summary?workspace_id=${encodeURIComponent(workspaceId)}`),

  seedFromDocument: (body: { workspaceId: string; paperId: number }) =>
    apiFetch<{
      preview: Record<string, unknown>;
      paper: { id: number; title: string };
    }>("/workflows/seed-from-document", {
      method: "POST",
      body: JSON.stringify({ workspace_id: body.workspaceId, paper_id: body.paperId }),
    }),

  applyDocumentSeed: (body: { workspaceId: string; preview: Record<string, unknown>; overwrite?: boolean }) =>
    apiFetch<{
      workspace: unknown;
      study_design: unknown;
      project_admin: unknown;
      applied: unknown;
    }>("/workflows/apply-document-seed", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: body.workspaceId,
        preview: body.preview,
        overwrite: body.overwrite ?? false,
      }),
    }),

  refreshFindingsSummary: (workspaceId: string) =>
    apiFetch<{
      summary: string;
      points: string[];
      source_count: number;
      updated_at: string | null;
    }>(`/workflows/findings-summary?workspace_id=${encodeURIComponent(workspaceId)}`, { method: "POST" }),

  listExtractionModules: () =>
    apiFetch<{ modules: ExtractionModuleDef[] }>("/extraction-modules"),

  listExtractions: (
    workspaceId: string,
    filters?: { paperId?: number; module?: string; status?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.paperId != null) params.set("paper_id", String(filters.paperId));
    if (filters?.module) params.set("module", filters.module);
    if (filters?.status) params.set("status", filters.status);
    const qs = params.toString();
    return apiFetch<{ extractions: ExtractionRecord[]; count: number }>(
      `/workspaces/${workspaceId}/extractions${qs ? `?${qs}` : ""}`
    );
  },

  upsertExtractions: (
    workspaceId: string,
    items: {
      paper_id: number;
      module: string;
      field: string;
      value?: string | null;
      source_quote?: string | null;
      source_page?: number | null;
      status?: "auto" | "confirmed" | "corrected";
      model_version?: string | null;
    }[]
  ) =>
    apiFetch<{ extractions: ExtractionRecord[]; count: number }>(
      `/workspaces/${workspaceId}/extractions`,
      { method: "POST", body: JSON.stringify({ items }) }
    ),

  patchExtraction: (
    workspaceId: string,
    extractionId: number,
    patch: {
      value?: string | null;
      source_quote?: string | null;
      source_page?: number | null;
      status?: "confirmed" | "corrected";
    }
  ) =>
    apiFetch<ExtractionRecord>(`/workspaces/${workspaceId}/extractions/${extractionId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  startExtraction: (
    workspaceId: string,
    options?: { paperIds?: number[]; modules?: string[]; sourceTypes?: string[] }
  ) =>
    apiFetch<{ job_id: string; status: string }>("/workflows/extract", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        paper_ids: options?.paperIds ?? [],
        modules: options?.modules ?? [],
        source_types: options?.sourceTypes ?? ["literature"],
      }),
    }),

  getExtractionJob: (jobId: string) =>
    apiFetch<{
      job_id: string;
      status: string;
      payload?: Record<string, unknown>;
      result?: {
        papers?: Array<Record<string, unknown>>;
        paper_count?: number;
        total_fields?: number;
        modules?: string[];
      };
      error?: string | null;
    }>(`/workflows/extract/jobs/${jobId}`),
};

export const queryKeys = {
  health: ["health"] as const,
  limits: ["limits"] as const,
  usage: ["usage"] as const,
  corpus: (sourceType?: string, workspaceId?: string) => ["corpus", sourceType, workspaceId] as const,
  findingsSummary: (workspaceId?: string) => ["findings-summary", workspaceId] as const,
  job: (id: string) => ["job", id] as const,
  profile: (userId?: string) => (userId ? (["profile", userId] as const) : (["profile"] as const)),
  llmSettings: (userId?: string) => (userId ? (["llm-settings", userId] as const) : (["llm-settings"] as const)),
  workspaces: (userId?: string) => (userId ? (["workspaces", userId] as const) : (["workspaces"] as const)),
  calendar: (workspaceId?: string) => ["calendar", workspaceId ?? "all"] as const,
  labBook: (workspaceId?: string) => ["lab-book", workspaceId] as const,
  projectAdmin: (workspaceId?: string) => ["project-admin", workspaceId] as const,
};
