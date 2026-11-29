"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Layers, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { AcpProfileItem } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

function statusClass(status: AcpProfileItem["status"]): string {
  if (status === "active") return "bg-emerald-950 text-emerald-300";
  if (status === "cooldown") return "bg-amber-950 text-amber-300";
  if (status === "auth_required") return "bg-rose-950 text-rose-300";
  return "bg-zinc-900 text-zinc-400";
}

export function AcpProfilePoolSection() {
  const qc = useQueryClient();
  const [showAdd, setShowAdd] = useState(false);
  const [id, setId] = useState("");
  const [label, setLabel] = useState("");
  const [tier, setTier] = useState<"pro" | "plus" | "standard">("pro");
  const [appDir, setAppDir] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const { data: profiles = [], isLoading } = useQuery({
    queryKey: ["acp-profiles"],
    queryFn: ariaApi.listAcpProfiles,
    refetchInterval: 15000,
  });

  const invalidate = () => void qc.invalidateQueries({ queryKey: ["acp-profiles"] });

  const addMut = useMutation({
    mutationFn: () => ariaApi.upsertAcpProfile({ id, label: label || id, tier, app_data_dir: appDir }),
    onSuccess: (created) => {
      setNotice(`Added profile '${created.id}'. Run: ${created.login_command}`);
      setShowAdd(false);
      setId("");
      setLabel("");
      setAppDir("");
      invalidate();
    },
    onError: (e) => setNotice(e instanceof Error ? e.message : "Failed to save profile"),
  });

  const resetMut = useMutation({
    mutationFn: (pid: string) => ariaApi.resetAcpProfile(pid),
    onSuccess: (p) => {
      setNotice(`Profile '${p.id}' reset to ACTIVE.`);
      invalidate();
    },
  });

  const toggleMut = useMutation({
    mutationFn: (p: AcpProfileItem) => ariaApi.patchAcpProfile(p.id, { enabled: !p.enabled }),
    onSuccess: invalidate,
  });

  const delMut = useMutation({
    mutationFn: (pid: string) => ariaApi.deleteAcpProfile(pid),
    onSuccess: invalidate,
  });

  return (
    <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
          <Layers className="w-3.5 h-3.5 text-sky-400" /> Antigravity Multi-Account Pool (Pro RR -&gt; Plus RR)
        </h3>
        <button
          type="button"
          onClick={() => setShowAdd((v) => !v)}
          className="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 text-[10px] font-mono font-semibold text-black inline-flex items-center gap-1 cursor-pointer"
        >
          <Plus className="w-3 h-3" /> {showAdd ? "Cancel" : "Add Pro/Plus Profile"}
        </button>
      </div>

      {notice && (
        <div className="px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-[11px] font-mono text-zinc-300">
          {notice}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            addMut.mutate();
          }}
          className="p-3 rounded bg-black border border-zinc-800 grid grid-cols-1 md:grid-cols-4 gap-2 text-xs font-mono"
        >
          <input
            value={id}
            onChange={(e) => setId(e.target.value)}
            placeholder="id (e.g. pro-2)"
            required
            className="px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
          />
          <input
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="label (e.g. Pro Account 2)"
            className="px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
          />
          <select
            value={tier}
            onChange={(e) => setTier(e.target.value as "pro" | "plus" | "standard")}
            className="px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
          >
            <option value="pro">tier: PRO</option>
            <option value="plus">tier: PLUS</option>
            <option value="standard">tier: STANDARD</option>
          </select>
          <div className="flex gap-1.5">
            <input
              value={appDir}
              onChange={(e) => setAppDir(e.target.value)}
              placeholder="app-data-dir (antigravity-pro-2)"
              required
              className="flex-1 min-w-0 px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
            />
            <button
              type="submit"
              disabled={addMut.isPending}
              className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-black font-semibold cursor-pointer"
            >
              Save
            </button>
          </div>
        </form>
      )}

      {isLoading ? (
        <div className="text-xs font-mono text-zinc-500">Loading ACP profile pool...</div>
      ) : (
        <div className="space-y-1.5">
          {profiles.map((p) => (
            <div
              key={p.id}
              className="p-2.5 rounded bg-black border border-zinc-900 flex flex-wrap items-center justify-between gap-2 text-xs"
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="font-mono font-semibold text-zinc-100">{p.label}</span>
                  <span className="px-1.5 py-0.5 rounded bg-sky-950 text-sky-300 font-mono text-[10px] uppercase">
                    {p.tier}
                  </span>
                  <span className={cn("px-1.5 py-0.5 rounded font-mono text-[10px] uppercase", statusClass(p.status))}>
                    {p.status}
                  </span>
                  {!p.enabled && (
                    <span className="px-1.5 py-0.5 rounded bg-zinc-900 text-zinc-500 font-mono text-[10px]">
                      PAUSED
                    </span>
                  )}
                </div>
                <div className="text-[10px] font-mono text-zinc-500 truncate">
                  dir={p.app_data_dir} · reqs={p.requests_count} · fails={p.consecutive_failures}
                  {p.last_error ? ` · ${p.last_error.slice(0, 60)}` : ""}
                </div>
              </div>

              <div className="flex items-center gap-1 text-[10px] font-mono">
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
                <button
                  type="button"
                  onClick={() => toggleMut.mutate(p)}
                  className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 cursor-pointer"
                >
                  {p.enabled ? "Pause" : "Enable"}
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
          ))}
        </div>
      )}
    </section>
  );
}
