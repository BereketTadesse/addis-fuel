"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch } from "@/lib/api";
import { formatRelativeAge } from "@/lib/status";

interface TrustPrivilege {
  operation: string;
  label: string;
  min_trust_score: number;
  allowed: boolean;
}

interface ReputationSummary {
  user_id: string;
  display_name: string | null;
  trust_score: number;
  reputation_level: string;
  is_banned: boolean;
  total_reports: number;
  validated_reports: number;
  invalidated_reports: number;
  verified_stations_added: number;
  successful_confirmations: number;
  last_trust_update_at: string | null;
  privileges: TrustPrivilege[];
}

interface TrustEventRow {
  id: string;
  previous_score: number;
  new_score: number;
  score_change: number;
  reason: string;
  created_at: string;
  evidence: Record<string, unknown> | null;
}

const REASON_LABELS: Record<string, string> = {
  fuel_report_corroborated: "Fuel report independently corroborated",
  queue_report_corroborated: "Queue report independently corroborated",
  station_verified: "Submitted fuel station verified",
  station_confirmation_validated: "Station verification confirmed",
  false_report: "Confirmed false fuel report",
  fake_station: "Confirmed fake station submission",
  deliberate_manipulation: "Confirmed deliberate manipulation",
  admin_adjustment: "Administrative trust adjustment",
  reward_reversal: "Reputation event reversed",
};

export default function ProfileReputationPage() {
  const { loading, isAuthenticated, promptLogin } = useAuth();
  const [summary, setSummary] = useState<ReputationSummary | null>(null);
  const [events, setEvents] = useState<TrustEventRow[]>([]);
  const [totalEvents, setTotalEvents] = useState(0);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const limit = 10;

  const loadReputation = useCallback(async () => {
    if (!isAuthenticated) return;
    setError(null);
    const [rep, hist] = await Promise.all([
      apiFetch<ReputationSummary>("/api/auth/me/reputation", { requireAuth: true }),
      apiFetch<{ items: TrustEventRow[]; total: number }>(
        `/api/auth/me/trust-history?limit=${limit}&offset=${offset}`,
        { requireAuth: true }
      ),
    ]);
    setSummary(rep);
    setEvents(hist.items);
    setTotalEvents(hist.total);
  }, [isAuthenticated, offset]);

  useEffect(() => {
    loadReputation().catch((err) =>
      setError(err instanceof Error ? err.message : "Could not load reputation details.")
    );
  }, [loadReputation]);

  if (!loading && !isAuthenticated) {
    return (
      <div className="px-4 py-8 max-w-lg mx-auto">
        <div className="bg-white border border-[#CBD5E1] rounded-xl p-5 flex flex-col gap-3">
          <h1 className="text-[20px] font-bold text-[#00173B]">My Trust &amp; Reputation</h1>
          <p className="text-[13px] text-[#44474F]">
            Sign in with Google to view your trust score, contribution stats, and privileges.
          </p>
          <button
            type="button"
            onClick={() => promptLogin("/profile", "view your reputation")}
            className="self-start min-h-[42px] px-4 rounded-xl bg-[#00173B] text-white text-[13px] font-bold"
          >
            Sign in with Google
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="px-4 pt-3 pb-10 max-w-2xl mx-auto flex flex-col gap-4">
      {error && (
        <div className="p-3 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-bold">
          {error}
        </div>
      )}

      {summary && (
        <>
          <div className="bg-white border border-[#CBD5E1] rounded-xl p-4 flex flex-col gap-3">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h1 className="text-[20px] font-bold text-[#00173B]">
                  {summary.display_name || "Driver Reputation"}
                </h1>
                <span className="inline-block mt-1 px-2.5 py-0.5 rounded-full bg-[#E2E7FF] text-[#00173B] text-[12px] font-bold">
                  {summary.reputation_level}
                </span>
              </div>
              <div className="text-right">
                <div className="text-[28px] font-extrabold text-[#00173B] tabular-nums leading-none">
                  {summary.trust_score.toFixed(2)}
                </div>
                <span className="text-[11px] font-semibold text-[#44474F]">Trust Score (0.00–1.00)</span>
              </div>
            </div>

            {summary.is_banned && (
              <div className="p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-bold">
                Your account is currently restricted from submitting reports or stations.
              </div>
            )}

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
              <div className="p-2.5 rounded-lg bg-[#F2F3FF]">
                <div className="text-[18px] font-extrabold text-[#00173B] tabular-nums">
                  {summary.total_reports}
                </div>
                <div className="text-[11px] font-semibold text-[#44474F]">Total Reports</div>
              </div>
              <div className="p-2.5 rounded-lg bg-[#F2F3FF]">
                <div className="text-[18px] font-extrabold text-[#15803D] tabular-nums">
                  {summary.validated_reports}
                </div>
                <div className="text-[11px] font-semibold text-[#44474F]">Validated</div>
              </div>
              <div className="p-2.5 rounded-lg bg-[#F2F3FF]">
                <div className="text-[18px] font-extrabold text-[#00173B] tabular-nums">
                  {summary.verified_stations_added}
                </div>
                <div className="text-[11px] font-semibold text-[#44474F]">Stations Verified</div>
              </div>
              <div className="p-2.5 rounded-lg bg-[#F2F3FF]">
                <div className="text-[18px] font-extrabold text-[#00173B] tabular-nums">
                  {summary.successful_confirmations}
                </div>
                <div className="text-[11px] font-semibold text-[#44474F]">Confirmations</div>
              </div>
            </div>
          </div>

          <section className="bg-white border border-[#CBD5E1] rounded-xl p-4 flex flex-col gap-2">
            <h2 className="text-[15px] font-bold text-[#00173B]">Contribution Privileges</h2>
            {summary.privileges.map((priv) => (
              <div
                key={priv.operation}
                className="flex items-center justify-between gap-2 py-1.5 border-b last:border-b-0 border-[#E2E8F0] text-[13px]"
              >
                <div>
                  <span className="font-semibold text-[#131B2E]">{priv.label}</span>
                  <span className="block text-[11px] text-[#44474F]">
                    Requires trust score {priv.min_trust_score.toFixed(2)}+
                  </span>
                </div>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                    priv.allowed
                      ? "bg-[#92F5A4] text-[#00210A]"
                      : "bg-[#FFDAD6] text-[#93000A]"
                  }`}
                >
                  {priv.allowed ? "Unlocked" : "Restricted"}
                </span>
              </div>
            ))}
          </section>

          <section className="bg-white border border-[#CBD5E1] rounded-xl p-4 flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h2 className="text-[15px] font-bold text-[#00173B]">
                Recent Reputation Changes ({totalEvents})
              </h2>
              <Link href="/" className="text-[12px] font-bold text-[#0F2C59] underline">
                Back to Map
              </Link>
            </div>
            {events.length === 0 && (
              <p className="text-[13px] text-[#44474F]">
                No trust score changes yet. Submit accurate fuel or queue reports to build trust!
              </p>
            )}
            {events.map((ev) => {
              const positive = ev.score_change >= 0;
              return (
                <div
                  key={ev.id}
                  className="py-2 border-b last:border-b-0 border-[#E2E8F0] flex items-center justify-between gap-3"
                >
                  <div>
                    <div className="text-[13px] font-bold text-[#131B2E]">
                      {REASON_LABELS[ev.reason] ?? ev.reason}
                    </div>
                    <div className="text-[11px] text-[#44474F]">
                      {ev.previous_score.toFixed(2)} → {ev.new_score.toFixed(2)} ·{" "}
                      {formatRelativeAge(ev.created_at)}
                    </div>
                  </div>
                  <span
                    className={`px-2.5 py-1 rounded-full text-[12px] font-extrabold tabular-nums ${
                      positive
                        ? "bg-[#92F5A4] text-[#00210A]"
                        : "bg-[#FFDAD6] text-[#93000A]"
                    }`}
                  >
                    {positive ? "+" : ""}
                    {ev.score_change.toFixed(2)}
                  </span>
                </div>
              );
            })}
            {totalEvents > limit && (
              <div className="flex justify-between pt-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((o) => Math.max(0, o - limit))}
                  className="px-3 py-1.5 rounded-lg border border-[#CBD5E1] text-[12px] font-bold disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={offset + limit >= totalEvents}
                  onClick={() => setOffset((o) => o + limit)}
                  className="px-3 py-1.5 rounded-lg border border-[#CBD5E1] text-[12px] font-bold disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

