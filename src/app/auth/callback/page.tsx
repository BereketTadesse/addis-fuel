"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getSupabaseClient } from "@/lib/supabase";
import { resolvePostLoginRoute } from "@/lib/auth-redirect";

export default function AuthCallbackPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const supabase = getSupabaseClient();
    if (!supabase) {
      router.replace("/");
      return;
    }

    let handled = false;
    const finishRedirect = async () => {
      if (handled) return;
      handled = true;
      const target = await resolvePostLoginRoute();
      router.replace(target);
    };

    const params = new URLSearchParams(window.location.search);
    const errDesc = params.get("error_description") || params.get("error");
    if (errDesc) {
      setError(errDesc);
      return;
    }

    // supabase-js with detectSessionInUrl: true automatically exchanges PKCE code / hash
    supabase.auth.getSession().then(({ data, error: sessionErr }) => {
      if (sessionErr) {
        setError(sessionErr.message);
        return;
      }
      if (data.session) {
        finishRedirect();
      }
    });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, session) => {
      if ((event === "SIGNED_IN" || event === "TOKEN_REFRESHED") && session) {
        finishRedirect();
      }
    });

    return () => subscription.unsubscribe();
  }, [router]);

  return (
    <div className="px-4 py-12 max-w-md mx-auto text-center flex flex-col items-center gap-3">
      {error ? (
        <>
          <h1 className="text-[18px] font-bold text-[#DC2626]">Sign-in Failed</h1>
          <p className="text-[13px] text-[#44474F]">{error}</p>
          <button
            type="button"
            onClick={() => router.replace("/")}
            className="min-h-[44px] px-4 rounded-lg bg-[#00173B] text-white text-[13px] font-bold"
          >
            Back to Map
          </button>
        </>
      ) : (
        <>
          <div className="w-8 h-8 border-4 border-[#00173B] border-t-transparent rounded-full animate-spin" />
          <p className="text-[14px] font-bold text-[#00173B]">Completing Google sign-in...</p>
        </>
      )}
    </div>
  );
}

