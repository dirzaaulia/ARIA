"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ChevronDown, RotateCcw, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import type { AcpProfileItem } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

function dotClass(p: AcpProfileItem | undefined): string {
  if (!p) return "bg-zinc-500";
  const h = p.quota_health;
  if (h === "exhausted" || h === "auth_required") return "bg-rose-400 animate-pulse";
  if (h === "low") return "bg-amber-400";
  return "bg-emerald-400";
}

function softLimit(p: AcpProfileItem): number {
  return p.soft_quota_limit ?? (p.tier === "pro" ? 40 : p.tier === "plus" ? 20 : 15);
}

export function AcpAccountSwitcher() {
  const qc = useQueryClient();
  const setTab = useControlStore((s) => s.setTab);
  const [open, setOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  const { data: profiles = [] } = useQuery({
    queryKey: ["acp-profiles"],
    queryFn: ariaApi.listAcpProfiles,
    refetchInterval: 15000,
  });

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["acp-profiles"] });
    void qc.invalidateQueries({ queryKey: ["fleet"] });
  };

  const activateMut = useMutation({
    mutationFn: (pid: string) => ariaApi.activateAcpProfile(pid),
    onSuccess: () => {
      invalidate();
      setOpen(false);
    },
  });

  const pauseMut = useMutation({
    mutationFn: (pid: string) => ariaApi.patchAcpProfile(pid, { enabled: false }),
    onSuccess: invalidate,
  });

  const resetMut = useMutation({
    mutationFn: (pid: string) => ariaApi.resetAcpProfile(pid),
    onSuccess: invalidate,
  });

  if (profiles.length === 0) return null;

  const active = profiles.find((p) => p.enabled);
  const health = active?.quota_health ?? "healthy";
  const pillBorder =
    !active
      ? "border-zinc-800 text-zinc-400"
      : health === "exhausted" || health === "auth_required"
        ? "border-rose-700/80 bg-rose-950/40 text-rose-200"
        : health === "low"
          ? "border-amber-700/80 bg-amber-950/30 text-amber-200"
          : "border-zinc-800 bg-zinc-900/90 text-zinc-200";

  return (
    <div ref={boxRef} className="relative ml-1">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title="Active Antigravity Account (Policy-Safe Manual Switcher)"
        className={cn(
          "px-2.5 py-1 rounded-md border text-[11px] font-mono inline-flex items-center gap-1.5 hover:border-zinc-600 transition cursor-pointer",
          pillBorder
        )}
      >
        <span className={cn("w-2 h-2 rounded-full flex-shrink-0", dotClass(active))} />
        {active ? (
          <>
            <span className="uppercase text-sky-400 font-semibold">{active.tier}</span>
            <span className="max-w-28 truncate">{active.label}</span>
            <span className="text-zinc-400">
              {active.requests_count}/{softLimit(active)}
            </span>
            {(health === "low" || health === "exhausted" || health === "auth_required") && (
              <AlertTriangle className="w-3 h-3 flex-shrink-0" />
            )}
          </>
        ) : (
          <span>ACP: Paused ($0 Native)</span>
        )}
        <ChevronDown className="w-3 h-3 text-zinc-400" />
      </button>

      {open && (
        <div className="absolute right-0 mt-1.5 w-80 rounded-lg border border-zinc-800 bg-[#0b0b0e] shadow-2xl z-50 p-2 space-y-1.5 text-xs">
          <div className="px-1.5 py-1 flex items-center justify-between text-[10px] font-mono text-zinc-400 border-b border-zinc-800/80">
            <span className="inline-flex items-center gap-1 text-emerald-300">
              <ShieldCheck className="w-3 h-3" /> 1 Active Account (Policy-Safe)
            </span>
            <button
              type="button"
              onClick={() => {
                setTab("fleet");
                setOpen(false);
              }}
              className="text-sky-400 hover:underline cursor-pointer"
            >
              Manage
            </button>
          </div>

          <div className="max-h-72 overflow-y-auto space-y-1">
            {profiles.map((p) => {
              const limit = softLimit(p);
              const pct = Math.min(100, Math.round((p.usage_ratio ?? p.requests_count / limit) * 100));
              return (
                <div
                  key={p.id}
                  className={cn(
                    "p-2 rounded bg-black/80 border space-y-1",
                    p.enabled ? "border-emerald-700/70" : "border-zinc-900"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0 flex items-center gap-1.5">
                      <span className={cn("w-1.5 h-1.5 rounded-full flex-shrink-0", dotClass(p))} />
                      <span className="font-mono text-[11px] font-semibold text-zinc-100 truncate">
                        {p.label}
                      </span>
                      <span className="px-1 rounded bg-sky-950 text-sky-300 text-[9px] font-mono uppercase">
                        {p.tier}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 text-[10px] font-mono flex-shrink-0">
                      {(p.requests_count > 0 || p.consecutive_failures > 0 || p.status !== "active") && (
                        <button
                          type="button"
                          onClick={() => resetMut.mutate(p.id)}
                          title="Reset quota usage counter & cooldown"
                          className="p-1 rounded bg-zinc-900 hover:bg-zinc-800 text-emerald-300 cursor-pointer"
                        >
                          <RotateCcw className="w-3 h-3" />
                        </button>
                      )}
                      {p.enabled ? (
                        <button
                          type="button"
                          onClick={() => pauseMut.mutate(p.id)}
                          className="px-2 py-0.5 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 cursor-pointer"
                        >
                          Pause
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => activateMut.mutate(p.id)}
                          className="px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-500 text-black font-semibold cursor-pointer"
                        >
                          Switch
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-1 rounded-full bg-zinc-900 overflow-hidden">
                      <div
                        className={cn(
                          "h-full",
                          p.quota_health === "exhausted" || p.quota_health === "auth_required"
                            ? "bg-rose-500"
                            : p.quota_health === "low"
                              ? "bg-amber-400"
                              : "bg-emerald-500"
                        )}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    <span className="text-[10px] font-mono text-zinc-400">
                      {p.requests_count}/{limit}
                    </span>
                  </div>
                  {p.quota_warning && (
                    <div className="text-[10px] font-mono text-amber-300 truncate">{p.quota_warning}</div>
                  )}
                </div>
              );
            })}
          </div>

          <div className="px-1.5 pt-1 text-[10px] font-mono text-zinc-500 border-t border-zinc-800/80">
            Manual switch · auto fallback uses $0 REST models
          </div>
        </div>
      )}
    </div>
  );
}
