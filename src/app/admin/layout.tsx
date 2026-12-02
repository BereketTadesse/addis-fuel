"use client";

import React from "react";
import { useAuth } from "@/components/AuthProvider";

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { user, profile, loading, isAuthenticated, promptLogin } = useAuth();

  if (loading) {
    return (
      <div className="px-4 py-10 max-w-4xl mx-auto text-[14px] text-[#44474F]">
        Verifying administrator session...
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="px-4 py-8 max-w-lg mx-auto">
        <div className="bg-white border border-[#CBD5E1] rounded-xl p-5 flex flex-col gap-3">
          <h1 className="text-[20px] font-bold text-[#00173B]">Administration Portal</h1>
          <p className="text-[13px] text-[#44474F]">
            Sign in with your Google administrator account to access system management tools.
          </p>
          <button
            type="button"
            onClick={() => promptLogin("/admin", "access administration dashboard")}
            className="self-start min-h-[42px] px-4 rounded-xl bg-[#00173B] text-white text-[13px] font-bold"
          >
            Sign in with Google
          </button>
        </div>
      </div>
    );
  }

  if (!profile || profile.role !== "admin" || profile.is_banned) {
    return (
      <div className="px-4 py-8 max-w-lg mx-auto">
        <div className="bg-white border border-[#CBD5E1] rounded-xl p-5 flex flex-col gap-3">
          <h1 className="text-[20px] font-bold text-[#93000A]">Administrator Access Required</h1>
          <p className="text-[13px] text-[#44474F]">
            Your account (<code>{profile?.id ?? user?.id}</code>) does not have active
            administrator privileges.
          </p>
        </div>
      </div>
    );
  }

  return <div className="max-w-5xl mx-auto px-4 pt-3 pb-12">{children}</div>;
}

