"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { Session, User } from "@supabase/supabase-js";
import { getSupabaseClient, isSupabaseConfigured } from "@/lib/supabase";
import { apiFetch } from "@/lib/api";

export interface BackendProfile {
  id: string;
  display_name: string | null;
  role: "driver" | "admin";
  trust_score: number;
  is_banned: boolean;
}

interface AuthContextValue {
  user: User | null;
  session: Session | null;
  profile: BackendProfile | null;
  loading: boolean;
  isAuthenticated: boolean;
  signInWithGoogle: (returnTo?: string) => Promise<void>;
  signOut: () => Promise<void>;
  promptLogin: (returnTo?: string, actionLabel?: string) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const RETURN_TO_KEY = "addis_fuel_return_to";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<BackendProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [modalState, setModalState] = useState<{
    open: boolean;
    returnTo?: string;
    actionLabel?: string;
  }>({ open: false });

  const syncBackendProfile = useCallback(async (activeSession: Session | null) => {
    if (!activeSession?.access_token) {
      setProfile(null);
      return;
    }
    try {
      const p = await apiFetch<BackendProfile>("/api/auth/me", { requireAuth: true });
      setProfile(p);
    } catch {
      // Backend may be offline in pure frontend preview; keep Supabase session
    }
  }, []);

  useEffect(() => {
    const supabase = getSupabaseClient();
    if (!supabase) {
      setLoading(false);
      return;
    }

    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session ?? null);
      setUser(data.session?.user ?? null);
      setLoading(false);
      syncBackendProfile(data.session ?? null);
    });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      setUser(nextSession?.user ?? null);
      setLoading(false);
      syncBackendProfile(nextSession);
    });

    return () => subscription.unsubscribe();
  }, [syncBackendProfile]);

  const signInWithGoogle = useCallback(async (returnTo?: string) => {
    const supabase = getSupabaseClient();
    if (!supabase || !isSupabaseConfigured()) {
      alert("Configure NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY first.");
      return;
    }
    const target =
      returnTo ||
      (typeof window !== "undefined"
        ? window.location.pathname + window.location.search
        : "/");
    try {
      sessionStorage.setItem(RETURN_TO_KEY, target);
    } catch {
      // ignore storage errors
    }

    await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: `${window.location.origin}/auth/callback`,
      },
    });
  }, []);

  const signOut = useCallback(async () => {
    const supabase = getSupabaseClient();
    if (supabase) {
      await supabase.auth.signOut();
    }
    setSession(null);
    setUser(null);
    setProfile(null);
  }, []);

  const promptLogin = useCallback((returnTo?: string, actionLabel?: string) => {
    setModalState({ open: true, returnTo, actionLabel });
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        session,
        profile,
        loading,
        isAuthenticated: Boolean(session?.access_token && user && !user.is_anonymous),
        signInWithGoogle,
        signOut,
        promptLogin,
      }}
    >
      {children}

      {modalState.open && (
        <div className="fixed inset-0 z-50 bg-[#0F172A]/60 flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white border border-[#CBD5E1] rounded-xl p-5 flex flex-col gap-4">
            <div className="flex items-start justify-between gap-2">
              <h2 className="text-[18px] font-bold text-[#00173B]">Sign in to Continue</h2>
              <button
                type="button"
                onClick={() => setModalState({ open: false })}
                className="min-w-[36px] min-h-[36px] rounded-lg text-[#44474F] hover:bg-[#EAEDFF]"
              >
                ✕
              </button>
            </div>
            <p className="text-[13px] text-[#44474F]">
              Sign in or create an account to{" "}
              <strong>{modalState.actionLabel || "submit fuel updates"}</strong>. This keeps Addis
              Fuel Tracker free from spam.
            </p>
            <button
              type="button"
              onClick={() => {
                const rt = modalState.returnTo;
                setModalState({ open: false });
                signInWithGoogle(rt);
              }}
              className="min-h-[48px] w-full bg-[#00173B] hover:bg-[#0F2C59] text-white font-bold text-[14px] rounded-lg flex items-center justify-center gap-2"
            >
              <span>Continue with Google</span>
            </button>
            <div className="grid grid-cols-2 gap-2">
              <a
                href="/login"
                onClick={() => {
                  try {
                    if (modalState.returnTo) sessionStorage.setItem(RETURN_TO_KEY, modalState.returnTo);
                  } catch {}
                  setModalState({ open: false });
                }}
                className="min-h-[44px] rounded-lg border border-[#CBD5E1] text-[#00173B] font-bold text-[13px] flex items-center justify-center"
              >
                Email / Phone Login
              </a>
              <a
                href="/register"
                onClick={() => {
                  try {
                    if (modalState.returnTo) sessionStorage.setItem(RETURN_TO_KEY, modalState.returnTo);
                  } catch {}
                  setModalState({ open: false });
                }}
                className="min-h-[44px] rounded-lg bg-[#EAEDFF] text-[#00173B] font-bold text-[13px] flex items-center justify-center"
              >
                Register
              </a>
            </div>
          </div>
        </div>
      )}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

