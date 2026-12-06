"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Radar, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { RegisteredModelItem } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

type FilterMode = "all" | "active" | "disabled" | "stealth";

const GATEWAY_RANK: Record<string, number> = {
  gemini: 1,
  groq: 2,
  openrouter: 3,
  nvidia: 4,
  cloudflare: 5,
  zai: 6,
  ollama: 7,
  corporate: 8,
  kilo: 9,
  opencode: 10,
  nous: 11,
  llm7: 12,
};

function statusTone(status: RegisteredModelItem["status"]): string {
  if (status === "active" || status === "qualified") return "bg-emerald-950 text-emerald-300";
  if (status === "degraded") return "bg-amber-950 text-amber-300";
  if (status === "disabled") return "bg-rose-950 text-rose-300";
  return "bg-zinc-900 text-zinc-300";
}

export function ModelRegistrySection() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<FilterMode>("all");
  const [qualifyingId, setQualifyingId] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const { data: models = [], isLoading } = useQuery({
    queryKey: ["model-registry"],
    queryFn: () => ariaApi.listModelRegistry(),
    refetchInterval: 20000,
  });

  const discoverMutation = useMutation({
    mutationFn: () => ariaApi.discoverModels(),
    onSuccess: (res) => {
      const gwCount = Object.keys(res.by_gateway).length;
      setBanner(`Discovered ${res.discovered_total} models across ${gwCount} gateways.`);
      void queryClient.invalidateQueries({ queryKey: ["model-registry"] });
    },
    onError: (err) => setBanner(err instanceof Error ? err.message : "Discovery failed"),
  });

  const qualifyMutation = useMutation({
    mutationFn: (registryId: string) => ariaApi.qualifyModel(registryId),
    onMutate: (registryId) => setQualifyingId(registryId),
    onSuccess: (res) => {
      setBanner(`Qualified ${res.id}: ${res.status.toUpperCase()} (${res.benchmark_score}%)`);
      void queryClient.invalidateQueries({ queryKey: ["model-registry"] });
    },
    onError: (err) => setBanner(err instanceof Error ? err.message : "Qualification failed"),
    onSettled: () => setQualifyingId(null),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => ariaApi.toggleModel(id, enabled),
    onSuccess: (res) => {
      setBanner(`${res.model_id}: ${res.status === "disabled" ? "Blocked for routing" : "Enabled"}`);
      void queryClient.invalidateQueries({ queryKey: ["model-registry"] });
    },
    onError: (err) => setBanner(err instanceof Error ? err.message : "Toggle failed"),
  });

  const filtered = models
    .filter((m) => {
      if (filter === "active") return m.status === "active" || m.status === "qualified";
      if (filter === "disabled") return m.status === "disabled";
      if (filter === "stealth") return m.trust_tier === "untrusted_stealth";
      return true;
    })
    .sort((a, b) => {
      const ga = GATEWAY_RANK[a.gateway] ?? 99;
      const gb = GATEWAY_RANK[b.gateway] ?? 99;
      if (ga !== gb) return ga - gb;
      return b.benchmark_score - a.benchmark_score || a.priority - b.priority;
    });

  return (
    <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
          <Radar className="w-3.5 h-3.5 text-emerald-400" /> Free & Stealth Model Registry ({models.length})
        </h3>
        <div className="flex items-center gap-1.5">
          {(["all", "active", "disabled", "stealth"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setFilter(mode)}
              className={cn(
                "px-2 py-1 rounded text-[10px] font-mono uppercase cursor-pointer",
                filter === mode
                  ? "bg-emerald-950 text-emerald-300 border border-emerald-800"
                  : "bg-zinc-900 text-zinc-400 hover:bg-zinc-800"
              )}
            >
              {mode}
            </button>
          ))}
          <button
            type="button"
            disabled={discoverMutation.isPending}
            onClick={() => discoverMutation.mutate()}
            className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-[10px] font-mono font-semibold text-black cursor-pointer"
          >
            {discoverMutation.isPending ? "Hunting..." : "Hunt & Discover Models"}
          </button>
        </div>
      </div>

      {banner && (
        <div className="px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-[11px] font-mono text-zinc-300">
          {banner}
        </div>
      )}

      {isLoading ? (
        <div className="text-xs text-zinc-500 font-mono">Loading model registry...</div>
      ) : filtered.length === 0 ? (
        <div className="text-xs text-zinc-500 font-mono">
          No models match filter &quot;{filter}&quot;. Click &quot;Hunt &amp; Discover Models&quot; to probe Tier A/B gateways.
        </div>
      ) : (
        <div className="max-h-72 overflow-y-auto space-y-1.5 pr-1">
          {filtered.slice(0, 60).map((m) => (
            <div
              key={m.id}
              className="p-2.5 rounded bg-black border border-zinc-900 flex flex-wrap items-center justify-between gap-2 text-xs"
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="font-mono font-semibold text-zinc-100 truncate">{m.model_id}</span>
                  <span className="px-1.5 py-0.5 rounded bg-zinc-900 text-[10px] font-mono text-zinc-400">
                    {m.gateway}
                  </span>
                  <span
                    className={cn(
                      "px-1.5 py-0.5 rounded text-[10px] font-mono inline-flex items-center gap-1",
                      m.trust_tier === "untrusted_stealth"
                        ? "bg-amber-950 text-amber-300"
                        : "bg-sky-950 text-sky-300"
                    )}
                  >
                    {m.trust_tier === "untrusted_stealth" ? (
                      <ShieldAlert className="w-2.5 h-2.5" />
                    ) : (
                      <ShieldCheck className="w-2.5 h-2.5" />
                    )}
                    {m.trust_tier.toUpperCase()}
                  </span>
                  <span className={cn("px-1.5 py-0.5 rounded text-[10px] font-mono uppercase", statusTone(m.status))}>
                    {m.status}
                  </span>
                </div>
                <div className="text-[10px] font-mono text-zinc-500">
                  {(() => {
                    const hasBench =
                      Boolean(m.last_verified) ||
                      m.benchmark_score > 0 ||
                      Object.keys(m.category_scores ?? {}).length > 0;
                    const benchText = hasBench ? `${Math.round(m.benchmark_score)}%` : "N/A";
                    const latencyText = m.avg_latency_ms > 0 ? `${Math.round(m.avg_latency_ms)}ms` : "N/A";
                    return (
                      <>
                        health {Math.round(m.health_score)}% · bench {benchText} ·{" "}
                        {typeof m.category_scores?.tool_calling === "number"
                          ? `tools ${Math.round(m.category_scores.tool_calling)}% · `
                          : ""}
                        latency {latencyText}
                      </>
                    );
                  })()}
                </div>
              </div>
              <div className="flex items-center gap-1.5 flex-shrink-0">
                <label className="inline-flex items-center gap-1 text-[10px] font-mono text-zinc-300 cursor-pointer select-none px-2 py-1 rounded bg-zinc-900 border border-zinc-800">
                  <input
                    type="checkbox"
                    checked={m.status !== "disabled"}
                    disabled={toggleMutation.isPending}
                    onChange={(e) => toggleMutation.mutate({ id: m.id, enabled: e.target.checked })}
                    className="accent-emerald-500 cursor-pointer"
                  />
                  <span>{m.status === "disabled" ? "Blocked" : "Allowed"}</span>
                </label>
                <button
                  type="button"
                  disabled={qualifyingId === m.id}
                  onClick={() => qualifyMutation.mutate(m.id)}
                  className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 disabled:opacity-50 text-[10px] font-mono text-zinc-200 inline-flex items-center gap-1 cursor-pointer"
                >
                  <FlaskConical className="w-3 h-3 text-sky-400" />
                  {qualifyingId === m.id ? "Testing..." : "Qualify"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
