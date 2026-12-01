import { apiFetch } from "@/lib/api";
import type { BackendProfile } from "@/components/AuthProvider";

export const RETURN_TO_KEY = "addis_fuel_return_to";

/**
 * Verify the active session token against /api/auth/me and route admins to /admin
 * and regular users to their saved return path (or /).
 */
export async function resolvePostLoginRoute(): Promise<string> {
  let saved: string | null = null;
  try {
    const raw = sessionStorage.getItem(RETURN_TO_KEY);
    if (raw && raw.startsWith("/")) {
      saved = raw;
    }
    sessionStorage.removeItem(RETURN_TO_KEY);
  } catch {
    // ignore storage errors
  }

  try {
    const profile = await apiFetch<BackendProfile>("/api/auth/me", { requireAuth: true });
    if (profile.role === "admin") {
      return saved && saved.startsWith("/admin") ? saved : "/admin";
    }
    if (saved && !saved.startsWith("/admin")) {
      return saved;
    }
    return "/";
  } catch {
    return saved || "/";
  }
}

