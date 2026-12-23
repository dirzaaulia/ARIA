"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Radar, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { AgentFleetResponse, RoutingPolicy } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { ModelRegistryRow } from "./ModelRegistryRow";

type FilterMode = "all" | "active" | "disabled" | "stealth";

const GATEWAY_RANK: Record<string, number> = {
  corporate: 1,
  gemini: 2,
  groq: 3,
  openrouter: 4,
  nvidia: 5,
  cloudflare: 6,
  zai: 7,
  ollama: 8,
  kilo: 9,
  opencode: 10,
  llm7: 11,
};

interface ModelRegistrySectionProps {
  providers?: AgentFleetResponse["llm_providers"];
  routingPolicy?: RoutingPolicy;
  privacy?: AgentFleetResponse["privacy"];
}

export function ModelRegistrySection({
  providers = [],
  routingPolicy = "hybrid_adaptive",
  privacy,
}: ModelRegistrySectionProps) {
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
      setBanner(`Discovered ${res.discovered_total} LLM models across ${gwCount} gateways (HF Top tagged).`);
      void queryClient.invalidateQueries({ queryKey: ["model-registry"] });
    },
    onError: (err) => setBanner(err instanceof Error ? err.message : "Discovery failed"),
  });

  const batchMutation = useMutation({
    mutationFn: () => ariaApi.qualifyBatch(),
    onSuccess: (res) => {
      setBanner(`Qualified batch: probed ${res.probed} models, promoted ${res.promoted_active} active.`);
      void queryClient.invalidateQueries({ queryKey: ["model-registry"] });
    },
    onError: (err) => setBanner(err instanceof Error ? err.message : "Batch qualification failed"),
  });

  const policyMutation = useMutation({
    mutationFn: (policy: RoutingPolicy) => ariaApi.setRoutingPolicy(policy),
    onSuccess: (res) => {
      setBanner(`Routing policy set to ${res.routing_policy}.`);
      void queryClient.invalidateQueries({ queryKey: ["fleet"] });
    },
    onError: (err) => setBanner(err instanceof Error ? err.message : "Policy update failed"),
  });

  const qualifyMutation = useMutation({
    mutationFn: (registryId: string) => ariaApi.qualifyModel(registryId),
    onMutate: (registryId) => setQualifyingId(registryId),
    onSuccess: (res) => {
      setBanner(`Qualified ${res.id}: ${res.status.toUpperCase()} (${res.benchmark_score ?? "N/A"}%)`);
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
      const aAct = a.status === "active" || a.status === "qualified" ? 0 : 1;
      const bAct = b.status === "active" || b.status === "qualified" ? 0 : 1;
      if (aAct !== bAct) return aAct - bAct;
      const ga = GATEWAY_RANK[a.gateway] ?? 99;
      const gb = GATEWAY_RANK[b.gateway] ?? 99;
      if (ga !== gb) return ga - gb;
      return b.benchmark_score - a.benchmark_score || b.priority - a.priority;
    });

  return (
    <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300 flex items-center gap-1.5">
          <Radar className="w-3.5 h-3.5 text-teal-400" /> $0 LLM Router &amp; Model Registry ({models.length})
        </h3>
        <div className="flex flex-wrap items-center gap-1.5">
          <label className="inline-flex items-center gap-1 text-[10px] font-mono text-zinc-400 bg-zinc-900 border border-zinc-800 rounded px-2 py-1">
            <Cpu className="w-3 h-3 text-teal-400" />
            <select
              aria-label="Routing Policy"
              value={routingPolicy}
              disabled={policyMutation.isPending}
              onChange={(e) => policyMutation.mutate(e.target.value as RoutingPolicy)}
              className="bg-transparent text-zinc-200 outline-none cursor-pointer"
            >
              <option value="hybrid_adaptive" className="bg-zinc-950">Hybrid Adaptive (RR + Score)</option>
              <option value="round_robin" className="bg-zinc-950">Round Robin</option>
              <option value="smart_rank" className="bg-zinc-950">Smart Rank (Best Score)</option>
              <option value="lowest_latency" className="bg-zinc-950">Lowest Latency</option>
            </select>
          </label>
          {(["all", "active", "disabled", "stealth"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setFilter(mode)}
              className={cn(
                "px-2 py-1 rounded text-[10px] font-mono uppercase cursor-pointer",
                filter === mode
                  ? "bg-teal-950 text-teal-200 border border-teal-800"
                  : "bg-zinc-900 text-zinc-400 hover:bg-zinc-800"
              )}
            >
              {mode}
            </button>
          ))}
          <button
            type="button"
            disabled={batchMutation.isPending}
            onClick={() => batchMutation.mutate()}
            className="px-2.5 py-1 rounded bg-zinc-800 hover:bg-zinc-700 disabled:opacity-50 text-[10px] font-mono text-teal-200 cursor-pointer"
          >
            {batchMutation.isPending ? "Qualifying..." : "Qualify Batch"}
          </button>
          <button
            type="button"
            disabled={discoverMutation.isPending}
            onClick={() => discoverMutation.mutate()}
            className="px-2.5 py-1 rounded bg-teal-500 hover:bg-teal-400 disabled:opacity-50 text-[10px] font-mono font-semibold text-black cursor-pointer"
          >
            {discoverMutation.isPending ? "Hunting..." : "Hunt & Discover Models"}
          </button>
        </div>
      </div>

      {privacy?.work_privacy_mode && (
        <div className="px-2.5 py-2 rounded bg-teal-950/30 border border-teal-900/60 text-[11px] font-mono text-teal-200/90 flex items-center gap-2">
          <ShieldCheck className="w-3.5 h-3.5 text-teal-400 flex-shrink-0" />
          <span>
            Work Privacy Mode active · Local DB enforced · Allowed: {privacy.allowed_providers.join(", ")}
          </span>
        </div>
      )}

      {providers.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {providers.map((p) => (
            <div
              key={p.id}
              title={`${p.name} · ${p.model}`}
              className={cn(
                "px-2 py-1 rounded bg-black border text-[10px] font-mono inline-flex items-center gap-1.5",
                p.privacy_blocked ? "border-zinc-900 opacity-60" : "border-zinc-800"
              )}
            >
              <span className={p.configured ? "text-zinc-200" : "text-zinc-600"}>{p.name}</span>
              {p.privacy_blocked ? (
                <span className="px-1 rounded bg-rose-950/80 text-rose-300 uppercase">
                  {p.block_reason === "stealth_off" ? "STEALTH OFF" : "WORK MODE"}
                </span>
              ) : (
                <span className={p.configured ? "text-teal-400" : "text-zinc-600"}>
                  {p.configured ? (p.circuit_state ?? "ready") : "off"}
                </span>
              )}
            </div>
          ))}
        </div>
      )}

      {banner && (
        <div className="px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-[11px] font-mono text-zinc-300">
          {banner}
        </div>
      )}

      {isLoading ? (
        <div className="text-xs text-zinc-400 font-mono">Loading model registry...</div>
      ) : filtered.length === 0 ? (
        <div className="text-xs text-zinc-400 font-mono">
          No models match filter &quot;{filter}&quot;. Click &quot;Hunt &amp; Discover Models&quot; to probe Tier A/B gateways.
        </div>
      ) : (
        <div className="max-h-72 overflow-y-auto space-y-1.5 pr-1">
          {filtered.slice(0, 80).map((m) => (
            <ModelRegistryRow
              key={m.id}
              model={m}
              toggling={toggleMutation.isPending}
              qualifying={qualifyingId === m.id && qualifyMutation.isPending}
              onToggle={(id, enabled) => toggleMutation.mutate({ id, enabled })}
              onQualify={(id) => qualifyMutation.mutate(id)}
            />
          ))}
        </div>
      )}
    </section>
  );
}
