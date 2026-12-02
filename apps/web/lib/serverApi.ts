import { cookies } from "next/headers";
import { API_URL, throwApiError } from "@/lib/api";
import { isAuthOptional, SOLO_USER_ID } from "@/lib/localMode";
import { createClient } from "@/lib/supabase/server";
import { ACTIVE_WORKSPACE_COOKIE } from "@/lib/workspaceStorage";

export async function getServerUserId(): Promise<string | null> {
  if (isAuthOptional()) return SOLO_USER_ID;
  const supabase = await createClient();
  const { data } = await supabase.auth.getUser();
  return data.user?.id ?? null;
}

export async function getServerAccessToken(): Promise<string | null> {
  if (isAuthOptional()) return null;
  const supabase = await createClient();
  const { data: userData } = await supabase.auth.getUser();
  if (!userData.user) return null;
  const { data: sessionData } = await supabase.auth.getSession();
  return sessionData.session?.access_token ?? null;
}

export async function getActiveWorkspaceIdFromCookie(): Promise<string | null> {
  const store = await cookies();
  const raw = store.get(ACTIVE_WORKSPACE_COOKIE)?.value;
  if (!raw) return null;
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

export async function serverApiGet<T>(path: string): Promise<T> {
  const token = await getServerAccessToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API_URL}${path}`, { headers, cache: "no-store" });
  if (!res.ok) {
    const text = await res.text();
    await throwApiError(res, text);
  }
  return res.json() as Promise<T>;
}
