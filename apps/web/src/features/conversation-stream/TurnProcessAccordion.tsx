"use client";

import { useQuery } from "@tanstack/react-query";
import { Brain, CheckCircle2, ChevronDown, ChevronRight, Loader2, ShieldCheck, Wrench, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import type { MissionEvent } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { ArtifactGallery, type ArtifactItem } from "./ArtifactGallery";

interface ToolStep {
  callId: string;
  label: string;
  detail?: string;
  outputPreview?: string;
  status: "running" | "completed" | "failed" | "auto_approved" | "denied";
  reason?: string;
}

const EMPTY_LIST: MissionEvent[] = [];

export function TurnProcessAccordion({
  missionId,
  conversationId,
  isRunning,
}: {
  missionId: string | null;
  conversationId?: string | null;
  isRunning: boolean;
}) {
  const liveEvents = useControlStore(
    (s) => (missionId ? s.liveEventsByMission[missionId] : undefined) ?? EMPTY_LIST
  );
  const [open, setOpen] = useState(isRunning);
  const [userToggled, setUserToggled] = useState(false);

  const { data: persistedEvents = [] } = useQuery({
    queryKey: ["mission-events", missionId],
    queryFn: () => ariaApi.getMissionEvents(missionId!),
    enabled: Boolean(missionId),
    staleTime: isRunning ? 1500 : 60_000,
  });

  useEffect(() => {
    if (!userToggled) setOpen(isRunning);
  }, [isRunning, userToggled]);

  const events = liveEvents.length >= persistedEvents.length ? liveEvents : persistedEvents;

  const { thoughtText, tools, planSteps, artifacts, roles, autoFixCount, reviewNotes } = useMemo(() => {
    const thoughts: string[] = [];
    const toolMap = new Map<string, ToolStep>();
    const plans: string[] = [];
    const arts: ArtifactItem[] = [];
    const roleSet = new Set<string>();
    let fixCount = 0;
    let latestReview = "";

    for (const ev of events) {
      if (ev.agent_role) roleSet.add(ev.agent_role);
      if (ev.kind === "thought_delta") {
        const txt = typeof ev.payload?.text === "string" ? ev.payload.text : "";
        if (txt) thoughts.push(txt);
      } else if (ev.kind === "plan_created" && Array.isArray(ev.payload?.steps)) {
        for (const s of ev.payload.steps) {
          if (typeof s === "string") plans.push(s);
        }
      } else if (ev.kind === "quality_retry" && ev.payload?.reason === "review_needs_fix") {
        fixCount += 1;
      } else if (ev.kind === "review_completed" && typeof ev.payload?.notes === "string") {
        latestReview = ev.payload.notes;
      } else if (ev.kind === "artifact_ready" && typeof ev.payload?.filename === "string") {
        const fname = ev.payload.filename;
        if (!arts.some((a) => a.filename === fname)) {
          arts.push({
            filename: fname,
            kind: String(ev.payload.kind ?? "android_screenshot"),
            tool: typeof ev.payload.tool === "string" ? ev.payload.tool : undefined,
          });
        }
      } else if (ev.kind === "tool_invoked") {
        const callId = String(ev.payload?.call_id ?? `${toolMap.size}`);
        const label = String(ev.payload?.tool ?? "tool");
        const detail = typeof ev.payload?.detail === "string" ? ev.payload.detail : undefined;
        toolMap.set(callId, { callId, label, detail, status: "running" });
      } else if (ev.kind === "tool_observed") {
        const callId = String(ev.payload?.call_id ?? "");
        const statusRaw = String(ev.payload?.status ?? "completed");
        const reason = typeof ev.payload?.reason === "string" ? ev.payload.reason : undefined;
        const outputPreview =
          typeof ev.payload?.output_preview === "string" ? ev.payload.output_preview : undefined;
        const status: ToolStep["status"] =
          statusRaw === "failed"
            ? "failed"
            : statusRaw === "denied"
              ? "denied"
              : statusRaw === "auto_approved"
                ? "auto_approved"
                : "completed";
        const existing = toolMap.get(callId);
        if (existing) {
          existing.status = status;
          if (reason) existing.reason = reason;
          if (outputPreview) existing.outputPreview = outputPreview;
        } else if (callId) {
          toolMap.set(callId, { callId, label: callId, status, reason, outputPreview });
        }
      }
    }
    const resolvedTools = Array.from(toolMap.values()).map((t) =>
      !isRunning && t.status === "running" ? { ...t, status: "completed" as const } : t
    );
    return {
      thoughtText: thoughts.join(""),
      tools: resolvedTools,
      planSteps: plans,
      artifacts: arts,
      roles: Array.from(roleSet),
      autoFixCount: fixCount,
      reviewNotes: latestReview,
    };
  }, [events, isRunning]);

  if (
    !missionId ||
    (!isRunning && !thoughtText && tools.length === 0 && planSteps.length === 0 && artifacts.length === 0 && !reviewNotes)
  ) {
    return null;
  }

  return (
    <div className="mb-2.5 rounded-lg border border-zinc-800/80 bg-[#060608] overflow-hidden">
      <button
        type="button"
        onClick={() => {
          setUserToggled(true);
          setOpen((v) => !v);
        }}
        className="w-full px-3 py-1.5 flex items-center justify-between gap-2 text-[11px] font-mono text-zinc-400 hover:text-zinc-200 hover:bg-zinc-900/50 transition cursor-pointer"
      >
        <span className="flex items-center gap-2 truncate">
          {open ? <ChevronDown className="w-3.5 h-3.5 flex-shrink-0" /> : <ChevronRight className="w-3.5 h-3.5 flex-shrink-0" />}
          {isRunning ? (
            <Loader2 className="w-3 h-3 animate-spin text-sky-400 flex-shrink-0" />
          ) : (
            <Brain className="w-3 h-3 text-zinc-400 flex-shrink-0" />
          )}
          <span className="truncate">
            {isRunning ? "Thinking & running tools..." : "Thought & Tools"}
            {tools.length > 0 ? ` · ${tools.length} tool${tools.length > 1 ? "s" : ""}` : ""}
          </span>
          {autoFixCount > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-amber-950/70 border border-amber-700/60 text-amber-300 text-[10px]">
              Auto-Fix x{autoFixCount}
            </span>
          )}
        </span>
        <span className="text-[10px] text-zinc-400 flex-shrink-0">{open ? "Hide" : "Show"}</span>
      </button>

      {open && (
        <div className="px-3 py-2 border-t border-zinc-800/70 space-y-2 text-[11px]">
          {roles.length > 0 && (
            <div className="flex flex-wrap gap-1 font-mono text-[10px]">
              {roles.map((r) => (
                <span key={r} className="px-1.5 py-0.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-300">
                  {r}
                </span>
              ))}
            </div>
          )}
          {planSteps.length > 0 && (
            <div className="space-y-0.5 text-zinc-400 font-mono">
              {planSteps.map((s, idx) => (
                <div key={idx} className="truncate">
                  {idx + 1}. {s}
                </div>
              ))}
            </div>
          )}

          {thoughtText && (
            <div className="text-zinc-400 whitespace-pre-wrap break-words leading-relaxed max-h-44 overflow-y-auto pr-1 font-sans">
              {thoughtText}
            </div>
          )}

          {tools.length > 0 && (
            <div className="space-y-1 font-mono">
              {tools.map((t) => (
                <details
                  key={t.callId}
                  className="rounded bg-zinc-950 border border-zinc-800/80 px-2 py-1"
                >
                  <summary className="flex items-center justify-between gap-2 cursor-pointer list-none">
                    <span className="flex items-center gap-1.5 text-zinc-300 truncate">
                      <Wrench className="w-3 h-3 text-zinc-400 flex-shrink-0" />
                      <span className="truncate">
                        {t.label}
                        {t.detail ? ` · ${t.detail}` : ""}
                      </span>
                    </span>
                    <span
                      className={cn(
                        "text-[10px] flex items-center gap-1 flex-shrink-0",
                        t.status === "running"
                          ? "text-sky-400"
                          : t.status === "failed" || t.status === "denied"
                            ? "text-rose-400"
                            : "text-emerald-400"
                      )}
                    >
                      {t.status === "running" ? (
                        <Loader2 className="w-3 h-3 animate-spin" />
                      ) : t.status === "auto_approved" ? (
                        <ShieldCheck className="w-3 h-3" />
                      ) : t.status === "failed" || t.status === "denied" ? (
                        <XCircle className="w-3 h-3" />
                      ) : (
                        <CheckCircle2 className="w-3 h-3" />
                      )}
                      <span>{t.status}</span>
                    </span>
                  </summary>
                  {(t.outputPreview || t.reason) && (
                    <div className="mt-1 pt-1 border-t border-zinc-900 text-[10px] text-zinc-400 break-words">
                      {t.reason && <div className="text-amber-300">{t.reason}</div>}
                      {t.outputPreview && <div>{t.outputPreview}</div>}
                    </div>
                  )}
                </details>
              ))}
            </div>
          )}
          {reviewNotes && (
            <div className="p-2 rounded bg-zinc-950 border border-zinc-800/80 text-zinc-300 font-sans whitespace-pre-wrap break-words max-h-32 overflow-y-auto">
              <div className="text-[10px] font-mono text-sky-300 mb-1">Code &amp; Security Review</div>
              {reviewNotes}
            </div>
          )}
        </div>
      )}
      <div className={artifacts.length > 0 && conversationId ? "px-3 pb-2" : "hidden"}>
        <ArtifactGallery conversationId={conversationId} artifacts={artifacts} />
      </div>
    </div>
  );
}
