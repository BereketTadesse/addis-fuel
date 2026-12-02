import { getSupabaseClient } from "./supabase";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const inflightGets = new Map<string, Promise<unknown>>();

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { requireAuth?: boolean } = {}
): Promise<T> {
  const { requireAuth = false, headers, ...rest } = options;
  const method = (rest.method || "GET").toUpperCase();

  // Deduplicate identical concurrent public/non-aborted GET requests
  if (method === "GET" && !requireAuth && !rest.signal) {
    const existing = inflightGets.get(path);
    if (existing) {
      return existing as Promise<T>;
    }
  }

  const run = async (): Promise<T> => {
    const reqHeaders = new Headers(headers);
    if (!reqHeaders.has("Content-Type") && rest.body) {
      reqHeaders.set("Content-Type", "application/json");
    }

    if (requireAuth) {
      const supabase = getSupabaseClient();
      if (!supabase) {
        throw new Error("Supabase authentication is not configured.");
      }
      const {
        data: { session },
      } = await supabase.auth.getSession();
      if (!session?.access_token) {
        throw new Error("Please sign in with Google to continue.");
      }
      reqHeaders.set("Authorization", `Bearer ${session.access_token}`);
    }

    const res = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: reqHeaders,
    });

    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      try {
        const body = await res.json();
        if (body?.detail) detail = String(body.detail);
      } catch {
        // ignore non-JSON error bodies
      }
      throw new Error(detail);
    }

    return (await res.json()) as T;
  };

  if (method === "GET" && !requireAuth && !rest.signal) {
    const p = run().finally(() => inflightGets.delete(path));
    inflightGets.set(path, p);
    return p;
  }

  return run();
}
