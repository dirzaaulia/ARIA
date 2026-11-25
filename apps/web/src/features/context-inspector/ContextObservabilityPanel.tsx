"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, Database, Search } from "lucide-react";
import { useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";

export function ContextObservabilityPanel() {
  const { activeWorkspaceId, selectedMissionId, liveEvents } = useControlStore();
  const [memQuery, setMemQuery] = useState("architecture");

  const { data: spans = [] } = useQuery({
    queryKey: ["otel-spans", selectedMissionId],
    queryFn: () => ariaApi.getSpans(selectedMissionId ?? undefined),
    refetchInterval: 5000,
  });

  const { data: memories = [], refetch } = useQuery({
    queryKey: ["memory-search", activeWorkspaceId, memQuery],
    queryFn: () => ariaApi.searchMemory(activeWorkspaceId, memQuery),
    enabled: Boolean(activeWorkspaceId && memQuery.trim()),
  });

  const contextEvents = liveEvents.filter((e) => e.kind === "context_built");
  const latestContext = contextEvents.at(-1);

  return (
    <div className="h-full overflow-y-auto p-4 space-y-5">
      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
          Progressive Context Slice Manifest
        </h3>
        {latestContext ? (
          <pre className="text-[11px] font-mono text-zinc-200 bg-black p-3 rounded border border-zinc-900 overflow-x-auto">
            {JSON.stringify(latestContext.payload, null, 2)}
          </pre>
        ) : (
          <div className="text-xs text-zinc-500">Dispatch a mission to inspect exact context delivered.</div>
        )}
      </section>

      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
            <Database className="w-3.5 h-3.5" /> Hybrid Memory Recall (pgvector + FastEmbed $0)
          </h3>
          <div className="flex items-center gap-1.5">
            <input
              value={memQuery}
              onChange={(e) => setMemQuery(e.target.value)}
              className="bg-black border border-zinc-800 rounded px-2 py-1 text-xs"
            />
            <button
              onClick={() => refetch()}
              className="px-2.5 py-1 rounded bg-zinc-900 border border-zinc-700 text-xs hover:text-white flex items-center gap-1 cursor-pointer"
            >
              <Search className="w-3 h-3" /> Query
            </button>
          </div>
        </div>
        <div className="space-y-2">
          {!memories.length && <div className="text-xs text-zinc-500">No verified memory entries matched yet.</div>}
          {memories.map((m) => (
            <div key={m.id} className="p-2.5 rounded bg-black border border-zinc-900 text-xs space-y-1">
              <div className="flex justify-between font-semibold text-zinc-200">
                <span>{m.title}</span>
                <span className="font-mono text-[10px] text-emerald-400">score {m.score}</span>
              </div>
              <p className="text-zinc-400">{m.content}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
          <Activity className="w-3.5 h-3.5" /> OpenTelemetry Spans (Postgres JSONB)
        </h3>
        <div className="space-y-1.5 font-mono text-[11px]">
          {!spans.length && <div className="text-zinc-500 font-sans text-xs">No OTel spans recorded yet.</div>}
          {spans.map((sp) => (
            <div
              key={sp.id}
              className="flex items-center justify-between p-2 rounded bg-black border border-zinc-900"
            >
              <span className="text-zinc-200">{sp.name}</span>
              <span className="text-zinc-500">{sp.mission_id}</span>
              <span className="text-emerald-400">{sp.duration_ms} ms</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
