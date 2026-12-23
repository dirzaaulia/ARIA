"use client";

import { FlaskConical, ShieldAlert, ShieldCheck, Sparkles } from "lucide-react";
import type { RegisteredModelItem } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

function statusTone(status: RegisteredModelItem["status"]): string {
  if (status === "active" || status === "qualified") return "bg-teal-950 text-teal-300";
  if (status === "degraded") return "bg-amber-950 text-amber-300";
  if (status === "disabled") return "bg-rose-950 text-rose-300";
  return "bg-zinc-900 text-zinc-300";
}

interface ModelRegistryRowProps {
  model: RegisteredModelItem;
  toggling: boolean;
  qualifying: boolean;
  onToggle: (id: string, enabled: boolean) => void;
  onQualify: (id: string) => void;
}

export function ModelRegistryRow({
  model: m,
  toggling,
  qualifying,
  onToggle,
  onQualify,
}: ModelRegistryRowProps) {
  const hasBench =
    Boolean(m.last_verified) ||
    m.benchmark_score > 0 ||
    Object.keys(m.category_scores ?? {}).length > 0;
  const benchText = hasBench ? `${Math.round(m.benchmark_score)}%` : "N/A";
  const latencyText = m.avg_latency_ms > 0 ? `${Math.round(m.avg_latency_ms)}ms` : "N/A";
  const isHfTop = m.capabilities.includes("hf_top");

  return (
    <div className="p-2.5 rounded bg-black border border-zinc-900 flex flex-wrap items-center justify-between gap-2 text-xs">
      <div className="min-w-0 space-y-0.5">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="font-mono font-semibold text-zinc-100 truncate">{m.model_id}</span>
          <span className="px-1.5 py-0.5 rounded bg-zinc-900 text-[10px] font-mono text-zinc-400">
            {m.gateway}
          </span>
          {isHfTop && (
            <span className="px-1.5 py-0.5 rounded bg-teal-950/90 border border-teal-800/70 text-[10px] font-mono text-teal-300 inline-flex items-center gap-0.5">
              <Sparkles className="w-2.5 h-2.5" /> HF TOP
            </span>
          )}
          <span
            className={cn(
              "px-1.5 py-0.5 rounded text-[10px] font-mono inline-flex items-center gap-1",
              m.trust_tier === "untrusted_stealth"
                ? "bg-amber-950/80 text-amber-300"
                : "bg-teal-950/70 text-teal-300"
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
          health {Math.round(m.health_score)}% · bench {benchText} ·{" "}
          {typeof m.category_scores?.tool_calling === "number"
            ? `tools ${Math.round(m.category_scores.tool_calling)}% · `
            : ""}
          latency {latencyText}
        </div>
      </div>
      <div className="flex items-center gap-1.5 flex-shrink-0">
        <label className="inline-flex items-center gap-1 text-[10px] font-mono text-zinc-300 cursor-pointer select-none px-2 py-1 rounded bg-zinc-900 border border-zinc-800">
          <input
            type="checkbox"
            checked={m.status !== "disabled"}
            disabled={toggling}
            onChange={(e) => onToggle(m.id, e.target.checked)}
            className="accent-teal-500 cursor-pointer"
          />
          <span>{m.status === "disabled" ? "Blocked" : "Allowed"}</span>
        </label>
        <button
          type="button"
          disabled={qualifying}
          onClick={() => onQualify(m.id)}
          className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-[10px] font-mono text-sky-300 inline-flex items-center gap-1 cursor-pointer"
        >
          <FlaskConical className="w-3 h-3" />
          {qualifying ? "Testing..." : "Qualify"}
        </button>
      </div>
    </div>
  );
}
