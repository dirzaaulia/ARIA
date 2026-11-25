"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleDot, Clock, ShieldAlert, Terminal, Wrench } from "lucide-react";
import { motion } from "motion/react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";

const STAGES = [
  { key: "plan_created", label: "Plan" },
  { key: "context_built", label: "Context" },
  { key: "approval_required", label: "Gate" },
  { key: "agent_started", label: "Execute" },
  { key: "quality_checked", label: "Verify" },
];

export function ExecutionPanel() {
  const { selectedMissionId, liveEvents, setTab } = useControlStore();
  const { data: missions = [] } = useQuery({ queryKey: ["missions"], queryFn: ariaApi.listMissions });
  const mission = missions.find((m) => m.id === selectedMissionId) ?? null;

  const events = selectedMissionId
    ? liveEvents.filter((e) => e.mission_id === selectedMissionId)
    : liveEvents;

  const seenKinds = new Set(events.map((e) => e.kind));

  if (!mission) {
    return (
      <div className="h-full flex items-center justify-center text-zinc-500 text-xs">
        Select or launch a mission to inspect its live Execution Graph and Activity Stream.
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="p-4 border-b border-zinc-800/80 bg-[#08080a] space-y-3">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="text-[11px] font-mono text-zinc-500">
              {mission.id} · {mission.workspace_id} · {mission.mode.toUpperCase()}
            </div>
            <h2 className="text-sm font-semibold text-white mt-0.5">{mission.objective}</h2>
          </div>
          {mission.status === "waiting_approval" && (
            <button
              onClick={() => setTab("approvals")}
              className="px-2.5 py-1 rounded bg-amber-400 text-black text-xs font-semibold flex items-center gap-1 cursor-pointer hover:bg-amber-300"
            >
              <ShieldAlert className="w-3.5 h-3.5" /> Review Approval
            </button>
          )}
        </div>

        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          {STAGES.map((st, idx) => {
            const reached = seenKinds.has(st.key) || mission.status === "completed";
            return (
              <div key={st.key} className="flex items-center gap-2">
                <div
                  className={cn(
                    "px-2.5 py-1 rounded-md border text-[11px] font-mono flex items-center gap-1.5",
                    reached
                      ? "bg-emerald-950/40 border-emerald-700/70 text-emerald-300"
                      : "bg-zinc-950 border-zinc-800 text-zinc-500"
                  )}
                >
                  {reached ? <CheckCircle2 className="w-3 h-3" /> : <CircleDot className="w-3 h-3" />}
                  <span>{st.label}</span>
                </div>
                {idx < STAGES.length - 1 && <div className="w-4 h-px bg-zinc-800" />}
              </div>
            );
          })}
        </div>

        {mission.plan_steps.length > 0 && (
          <div className="text-xs text-zinc-400 space-y-0.5 pl-2 border-l border-zinc-700">
            {mission.plan_steps.map((s, i) => (
              <div key={i} className="truncate">
                {i + 1}. {s}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-2.5 font-mono text-xs">
        {events.map((ev, idx) => (
          <motion.div
            key={`${ev.timestamp}-${idx}`}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            className="p-2.5 rounded-md bg-zinc-950 border border-zinc-800/80 space-y-1"
          >
            <div className="flex items-center justify-between text-[10px] text-zinc-400">
              <span className="flex items-center gap-1.5 font-semibold text-zinc-200">
                {ev.kind.includes("tool") ? <Wrench className="w-3 h-3" /> : <Terminal className="w-3 h-3" />}
                {ev.kind}
                {ev.agent_role && <span className="text-zinc-500">({ev.agent_role})</span>}
              </span>
              <span className="flex items-center gap-1">
                <Clock className="w-2.5 h-2.5" />
                {new Date(ev.timestamp).toLocaleTimeString()}
              </span>
            </div>
            <pre className="text-[11px] text-zinc-300 whitespace-pre-wrap break-words">
              {JSON.stringify(ev.payload, null, 2)}
            </pre>
          </motion.div>
        ))}

        {mission.final_output && (
          <div className="p-3 rounded-md bg-zinc-900/70 border border-zinc-700 font-sans text-xs text-zinc-100 whitespace-pre-wrap leading-relaxed">
            {mission.final_output}
          </div>
        )}
        {mission.error && (
          <div className="p-3 rounded-md bg-rose-950/40 border border-rose-800 text-xs text-rose-200">
            Error: {mission.error}
          </div>
        )}
      </div>
    </div>
  );
}
