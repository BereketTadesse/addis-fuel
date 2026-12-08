"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { getSupabaseClient, isSupabaseConfigured } from "@/lib/supabase";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/components/AuthProvider";
import { resolvePostLoginRoute } from "@/lib/auth-redirect";

interface AuthFormCardProps {
  initialMode?: "login" | "register";
}

function PasswordInput({
  id,
  value,
  onChange,
  placeholder = "Minimum 6 characters",
}: {
  id: string;
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
}) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="relative flex items-center">
      <input
        id={id}
        type={visible ? "text" : "password"}
        required
        minLength={6}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full min-h-[48px] pl-3 pr-11 bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg text-[14px]"
      />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? "Hide password" : "Show password"}
        className="absolute right-1.5 min-w-[36px] min-h-[36px] flex items-center justify-center rounded-md text-[#44474F] hover:text-[#00173B]"
      >
        {visible ? (
          <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
            <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
            <line x1="1" y1="1" x2="23" y2="23" />
          </svg>
        ) : (
          <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
            <circle cx="12" cy="12" r="3" />
          </svg>
        )}
      </button>
    </div>
  );
}

export function AuthFormCard({ initialMode = "login" }: AuthFormCardProps) {
  const router = useRouter();
  const { signInWithGoogle } = useAuth();
  const [mode, setMode] = useState<"login" | "register">(initialMode);

  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [phoneDigits, setPhoneDigits] = useState("");
  const [password, setPassword] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const isRegister = mode === "register";

  const switchMode = (nextMode: "login" | "register") => {
    setMode(nextMode);
    setError(null);
    setNotice(null);
  };

  const redirectAfterAuth = async () => {
    const target = await resolvePostLoginRoute();
    router.replace(target);
  };

  const requireSupabase = () => {
    const supabase = getSupabaseClient();
    if (!supabase || !isSupabaseConfigured()) {
      throw new Error(
        "Configure VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY in .env first."
      );
    }
    return supabase;
  };

  const handlePhoneChange = (raw: string) => {
    let digits = raw.replace(/\D/g, "");
    if (digits.startsWith("251")) digits = digits.slice(3);
    if (digits.startsWith("0")) digits = digits.slice(1);
    setPhoneDigits(digits.slice(0, 9));
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (phoneDigits.length !== 9) {
      setError("Please enter a valid 9-digit Ethiopian phone number (e.g. 911223344).");
      return;
    }
    setBusy(true);
    try {
      const phoneNumber = `+251${phoneDigits}`;
      const check = await apiFetch<{ available: boolean }>("/api/auth/phone-check", {
        method: "POST",
        body: JSON.stringify({ phone_number: phoneNumber }),
      });
      if (!check.available) {
        throw new Error("This phone number is already linked to another account.");
      }

      const supabase = requireSupabase();
      const { data, error: signUpErr } = await supabase.auth.signUp({
        email: email.trim(),
        password,
        options: {
          data: {
            full_name: displayName.trim() || undefined,
            phone: phoneNumber,
          },
          emailRedirectTo: `${window.location.origin}/auth/callback`,
        },
      });
      if (signUpErr) throw signUpErr;

      if (data.session) {
        await redirectAfterAuth();
      } else {
        setNotice("Account created! Check your email to confirm before signing in.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const supabase = requireSupabase();
      const { error: loginErr } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (loginErr) throw loginErr;
      await redirectAfterAuth();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid login credentials.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="px-4 py-6 max-w-md mx-auto w-full">
      <div className="bg-white border border-[#CBD5E1] rounded-xl p-5 flex flex-col gap-4">
        {/* Top Mode Toggle: Login | Register */}
        <div className="grid grid-cols-2 gap-1 bg-[#EAEDFF] p-1 rounded-lg border border-[#CBD5E1]">
          <button
            type="button"
            onClick={() => switchMode("login")}
            className={`min-h-[44px] rounded-md text-[14px] font-bold transition-colors ${
              !isRegister ? "bg-[#00173B] text-white" : "text-[#44474F]"
            }`}
          >
            Login
          </button>
          <button
            type="button"
            onClick={() => switchMode("register")}
            className={`min-h-[44px] rounded-md text-[14px] font-bold transition-colors ${
              isRegister ? "bg-[#00173B] text-white" : "text-[#44474F]"
            }`}
          >
            Register
          </button>
        </div>

        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-[19px] font-extrabold text-[#00173B]">
              {isRegister ? "Create Driver Account" : "Sign In to Continue"}
            </h1>
            <p className="text-[12px] text-[#44474F]">
              {isRegister
                ? "Enter your email, phone number, and password"
                : "Sign in with Google or Email & Password"}
            </p>
          </div>
          <Link href="/" className="text-[12px] font-bold text-[#0F2C59] underline">
            Map
          </Link>
        </div>

        {/* Google OAuth */}
        <button
          type="button"
          onClick={() => signInWithGoogle()}
          className="min-h-[48px] w-full bg-[#0F2C59] hover:bg-[#00173B] text-white font-bold text-[14px] rounded-lg flex items-center justify-center gap-2"
        >
          <span>Continue with Google</span>
        </button>

        <div className="flex items-center gap-2 text-[11px] font-bold uppercase text-[#747780]">
          <div className="h-px flex-1 bg-[#CBD5E1]" />
          <span>{isRegister ? "or register with email & phone" : "or login with"}</span>
          <div className="h-px flex-1 bg-[#CBD5E1]" />
        </div>

        {isRegister ? (
          <form onSubmit={handleRegister} className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <label htmlFor="reg-name" className="text-[12px] font-bold text-[#131B2E]">
                Display Name (optional)
              </label>
              <input
                id="reg-name"
                type="text"
                maxLength={100}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Abebe Kebede"
                className="w-full min-h-[48px] px-3 bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg text-[14px]"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="reg-email" className="text-[12px] font-bold text-[#131B2E]">
                Email *
              </label>
              <input
                id="reg-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="driver@example.com"
                className="w-full min-h-[48px] px-3 bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg text-[14px]"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="reg-phone" className="text-[12px] font-bold text-[#131B2E]">
                Phone Number (Ethiopia only) *
              </label>
              <div className="flex items-stretch w-full min-h-[48px] bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg overflow-hidden focus-within:border-2 focus-within:border-[#0F2C59]">
                <span className="px-3 bg-[#EAEDFF] border-r border-[#CBD5E1] flex items-center gap-1.5 text-[14px] font-bold text-[#00173B] select-none shrink-0">
                  <span aria-hidden="true">🇪🇹</span>
                  <span>+251</span>
                </span>
                <input
                  id="reg-phone"
                  type="tel"
                  inputMode="numeric"
                  required
                  minLength={9}
                  maxLength={9}
                  pattern="[0-9]{9}"
                  value={phoneDigits}
                  onChange={(e) => handlePhoneChange(e.target.value)}
                  placeholder="911223344"
                  className="flex-1 min-w-0 px-3 bg-transparent text-[14px] focus:outline-none tabular-nums"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="reg-password" className="text-[12px] font-bold text-[#131B2E]">
                Password *
              </label>
              <PasswordInput id="reg-password" value={password} onChange={setPassword} />
            </div>

            <button
              type="submit"
              disabled={busy}
              className="min-h-[48px] w-full bg-[#15803D] hover:bg-[#166534] text-white font-bold text-[14px] rounded-lg disabled:opacity-60"
            >
              {busy ? "Creating account..." : "Create Account"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleLogin} className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <label htmlFor="login-email" className="text-[12px] font-bold text-[#131B2E]">
                Email *
              </label>
              <input
                id="login-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="driver@example.com"
                className="w-full min-h-[48px] px-3 bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg text-[14px]"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="login-password" className="text-[12px] font-bold text-[#131B2E]">
                Password *
              </label>
              <PasswordInput id="login-password" value={password} onChange={setPassword} />
            </div>

            <button
              type="submit"
              disabled={busy}
              className="min-h-[48px] w-full bg-[#15803D] hover:bg-[#166534] text-white font-bold text-[14px] rounded-lg disabled:opacity-60"
            >
              {busy ? "Signing in..." : "Login"}
            </button>
          </form>
        )}

        {error && (
          <div className="p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
            {error}
          </div>
        )}
        {notice && (
          <div className="p-2.5 rounded-lg bg-[#92F5A4] text-[#00210A] text-[12px] font-semibold">
            {notice}
          </div>
        )}

        <div className="pt-2 border-t border-[#E2E8F0] text-center text-[13px] text-[#44474F]">
          {isRegister ? (
            <button
              type="button"
              onClick={() => switchMode("login")}
              className="font-bold text-[#00173B] underline"
            >
              Already have an account? Switch to Login
            </button>
          ) : (
            <button
              type="button"
              onClick={() => switchMode("register")}
              className="font-bold text-[#00173B] underline"
            >
              Need an account? Switch to Register
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
