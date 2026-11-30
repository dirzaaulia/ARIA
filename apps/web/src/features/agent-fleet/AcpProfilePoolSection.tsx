"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft, Copy, Layers, Plus, RotateCcw, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { AcpProfileItem } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { AddAcpProfileForm } from "./AddAcpProfileForm";

function quotaBadge(p: AcpProfileItem): { label: string; cls: string } {
  const h = p.quota_health ?? (p.status === "auth_required" ? "auth_required" : p.status === "cooldown" ? "exhausted" : "healthy");
  if (h === "auth_required") return { label: "AUTH REQUIRED", cls: "bg-rose-950 text-rose-300" };
  if (h === "exhausted") return { label: "QUOTA HIT", cls: "bg-rose-950 text-rose-300" };
  if (h === "low") return { label: "QUOTA LOW", cls: "bg-amber-950 text-amber-300" };
  return { label: "HEALTHY", cls: "bg-emerald-950 text-emerald-300" };
}

function quotaBarColor(p: AcpProfileItem): string {
  const h = p.quota_health;
  if (h === "exhausted" || h === "auth_required") return "bg-rose-500";
  if (h === "low" || (p.usage_ratio ?? 0) >= 0.75) return "bg-amber-400";
  return "bg-emerald-500";
}

export function AcpProfilePoolSection() {
  const qc = useQueryClient();
  const [showAdd, setShowAdd] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const { data: profiles = [], isLoading } = useQuery({
    queryKey: ["acp-profiles"],
    queryFn: ariaApi.listAcpProfiles,
    refetchInterval: 15000,
  });

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["acp-profiles"] });
    void qc.invalidateQueries({ queryKey: ["fleet"] });
  };

  const addMut = useMutation({
    mutationFn: (payload: { id: string; label: string; tier: "pro" | "plus" | "standard"; app_data_dir: string }) =>
      ariaApi.upsertAcpProfile(payload),
    onSuccess: (created) => {
      setNotice(`Saved '${created.id}'. Login once via: ${created.login_command}`);
      setShowAdd(false);
      invalidate();
    },
    onError: (e) => setNotice(e instanceof Error ? e.message : "Failed to save profile"),
  });

  const activateMut = useMutation({
    mutationFn: (pid: string) => ariaApi.activateAcpProfile(pid),
    onSuccess: (p) => {
      setNotice(`Switched active Antigravity account to '${p.label}'. All other accounts are on Standby.`);
      invalidate();
    },
  });

  const resetMut = useMutation({
    mutationFn: (pid: string) => ariaApi.resetAcpProfile(pid),
    onSuccess: (p) => {
      setNotice(`Profile '${p.id}' health & session usage counter reset.`);
      invalidate();
    },
  });

  const pauseMut = useMutation({
    mutationFn: (pid: string) => ariaApi.patchAcpProfile(pid, { enabled: false }),
    onSuccess: (p) => {
      setNotice(`Paused '${p.label}'. Fallback runs on $0 Native Engine until you switch active.`);
      invalidate();
    },
  });

  const delMut = useMutation({
    mutationFn: (pid: string) => ariaApi.deleteAcpProfile(pid),
    onSuccess: invalidate,
  });

  return (
    <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
          <Layers className="w-3.5 h-3.5 text-sky-400" /> Antigravity Accounts (Policy-Safe Manual Switch)
        </h3>
        <button
          type="button"
          onClick={() => setShowAdd((v) => !v)}
          className="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 text-[10px] font-mono font-semibold text-black inline-flex items-center gap-1 cursor-pointer"
        >
          <Plus className="w-3 h-3" /> {showAdd ? "Cancel" : "Add Pro/Plus Profile"}
        </button>
      </div>

      <div className="px-2.5 py-2 rounded bg-emerald-950/25 border border-emerald-900/50 text-[11px] font-mono text-emerald-200/90 flex items-start gap-2">
        <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0 mt-0.5" />
        <span>
          Only 1 account stays Active at a time (no automated Google account rotation). Switch manually below or from
          the top bar when quota looks low; automatic fallback uses `$0` REST models.
        </span>
      </div>

      {notice && (
        <div className="px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-[11px] font-mono text-zinc-300">
          {notice}
        </div>
      )}

      {showAdd && (
        <AddAcpProfileForm isPending={addMut.isPending} onSave={(payload) => addMut.mutate(payload)} />
      )}

      {isLoading ? (
        <div className="text-xs font-mono text-zinc-500">Loading ACP accounts...</div>
      ) : (
        <div className="space-y-1.5">
          {profiles.map((p) => {
            const badge = quotaBadge(p);
            const limit = p.soft_quota_limit ?? (p.tier === "pro" ? 40 : p.tier === "plus" ? 20 : 15);
            const pct = Math.min(100, Math.round((p.usage_ratio ?? p.requests_count / limit) * 100));
            return (
              <div
                key={p.id}
                className={cn(
                  "p-2.5 rounded bg-black border flex flex-wrap items-center justify-between gap-2 text-xs",
                  p.enabled ? "border-emerald-700/70" : "border-zinc-900"
                )}
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="font-mono font-semibold text-zinc-100">{p.label}</span>
                    <span
                      className={cn(
                        "px-1.5 py-0.5 rounded font-mono text-[10px] uppercase font-semibold",
                        p.enabled ? "bg-emerald-500/20 text-emerald-300" : "bg-zinc-900 text-zinc-500"
                      )}
                    >
                      {p.enabled ? "ACTIVE" : "STANDBY"}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-sky-950 text-sky-300 font-mono text-[10px] uppercase">
                      {p.tier}
                    </span>
                    <span className={cn("px-1.5 py-0.5 rounded font-mono text-[10px] uppercase", badge.cls)}>
                      {badge.label}
                    </span>
                  </div>

                  <div className="flex items-center gap-2 max-w-sm">
                    <div className="flex-1 h-1.5 rounded-full bg-zinc-900 overflow-hidden">
                      <div className={cn("h-full transition-all", quotaBarColor(p))} style={{ width: `${pct}%` }} />
                    </div>
                    <span className="text-[10px] font-mono text-zinc-400">
                      {p.requests_count}/{limit} reqs
                    </span>
                  </div>

                  <div className="text-[10px] font-mono text-zinc-500 truncate">
                    dir={p.app_data_dir} · fails={p.consecutive_failures}
                    {p.quota_warning ? ` · ${p.quota_warning}` : p.last_error ? ` · ${p.last_error.slice(0, 60)}` : ""}
                  </div>
                </div>

                <div className="flex items-center gap-1 text-[10px] font-mono">
                  {!p.enabled ? (
                    <button
                      type="button"
                      onClick={() => activateMut.mutate(p.id)}
                      disabled={activateMut.isPending}
                      className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-black font-semibold inline-flex items-center gap-1 cursor-pointer"
                    >
                      <ArrowRightLeft className="w-3 h-3" /> Switch Active
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => pauseMut.mutate(p.id)}
                      disabled={pauseMut.isPending}
                      className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 cursor-pointer"
                    >
                      Pause
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      void navigator.clipboard?.writeText(p.login_command);
                      setNotice(`Copied: ${p.login_command}`);
                    }}
                    title={p.login_command}
                    className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Copy className="w-3 h-3" /> Login Cmd
                  </button>
                  <button
                    type="button"
                    onClick={() => resetMut.mutate(p.id)}
                    className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-emerald-300 inline-flex items-center gap-1 cursor-pointer"
                  >
                    <RotateCcw className="w-3 h-3" /> Reset
                  </button>
                  {profiles.length > 1 && (
                    <button
                      type="button"
                      aria-label={`Delete ${p.id}`}
                      onClick={() => delMut.mutate(p.id)}
                      className="p-1 rounded bg-zinc-900 hover:bg-rose-950 text-rose-400 cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
