"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Bot, FileDiff, KeyRound, ShieldAlert, Terminal } from "lucide-react";
import { useEffect } from "react";
import { type ControlTab, useControlStore } from "@/entities/control-plane/store";
import { FleetPanel } from "@/features/agent-fleet/FleetPanel";
import { ApprovalPanel } from "@/features/approval-center/ApprovalPanel";
import { ContextObservabilityPanel } from "@/features/context-inspector/ContextObservabilityPanel";
import { ConversationPanel } from "@/features/conversation-stream/ConversationPanel";
import { DiffPanel } from "@/features/diff-center/DiffPanel";
import { WorkspaceSidebar } from "@/features/workspace-sidebar/WorkspaceSidebar";
import { ariaApi, createEventSocket, registerAuthHandler } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";
import { TokenPromptModal } from "@/shared/ui/TokenPromptModal";

const TABS: Array<{ id: ControlTab; label: string; icon: typeof Terminal }> = [
  { id: "stream", label: "Conversation", icon: Terminal },
  { id: "diff", label: "Code & Diff", icon: FileDiff },
  { id: "approvals", label: "Approvals", icon: ShieldAlert },
  { id: "context", label: "Context & OTel", icon: Activity },
  { id: "fleet", label: "Agent Fleet ($0)", icon: Bot },
];

export default function ControlCenterPage() {
  const qc = useQueryClient();
  const { activeTab, setTab, pushEvent, wsStatus, setWsStatus, authModalOpen, setAuthModalOpen } =
    useControlStore();

  const { data: approvals = [] } = useQuery({
    queryKey: ["approvals"],
    queryFn: ariaApi.listApprovals,
    refetchInterval: 4000,
  });

  useEffect(() => {
    registerAuthHandler(() => setAuthModalOpen(true));
    const params = new URLSearchParams(window.location.search);
    const magic = params.get("magic");
    if (magic) {
      void ariaApi
        .loginWithSession({ magic_code: magic })
        .then(() => {
          window.history.replaceState({}, "", window.location.pathname);
          setAuthModalOpen(false);
          qc.invalidateQueries();
        })
        .catch(() => setAuthModalOpen(true));
    }
    let wasReconnecting = false;
    const close = createEventSocket(
      (ev) => {
        pushEvent(ev);
        if (
          ev.kind === "worktree_ready" ||
          ev.kind === "mission_completed" ||
          ev.kind === "mission_failed" ||
          ev.kind === "approval_required" ||
          ev.kind === "approval_resolved"
        ) {
          qc.invalidateQueries({ queryKey: ["missions"] });
          qc.invalidateQueries({ queryKey: ["mission-events", ev.mission_id] });
          qc.invalidateQueries({ queryKey: ["messages"] });
          qc.invalidateQueries({ queryKey: ["conversations"] });
          qc.invalidateQueries({ queryKey: ["diffs"] });
          qc.invalidateQueries({ queryKey: ["approvals"] });
        }
      },
      (status) => {
        setWsStatus(status);
        if (status === "reconnecting") wasReconnecting = true;
        if (status === "connected" && wasReconnecting) {
          wasReconnecting = false;
          qc.invalidateQueries();
        }
      }
    );
    return close;
  }, [pushEvent, qc, setAuthModalOpen, setWsStatus]);

  return (
    <div className="h-screen w-screen flex flex-col bg-[#050505] text-zinc-100 overflow-hidden">
      <header className="h-11 px-4 border-b border-zinc-800/80 bg-[#08080a] flex items-center justify-between flex-shrink-0">
        <div className="flex items-center gap-3">
          <div
            className={cn(
              "w-2 h-2 rounded-full",
              wsStatus === "connected"
                ? "bg-emerald-400"
                : wsStatus === "reconnecting"
                  ? "bg-amber-400 animate-pulse"
                  : "bg-zinc-500"
            )}
          />
          <span className="text-xs font-bold tracking-widest uppercase">A.R.I.A.</span>
          <span className="text-[11px] font-mono text-zinc-500">
            Workspace Control Plane · $0 · {wsStatus}
          </span>
        </div>

        <nav className="flex items-center gap-1">
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={cn(
                  "px-3 py-1.5 rounded-md text-xs flex items-center gap-1.5 transition cursor-pointer",
                  active ? "bg-zinc-800 text-white font-semibold" : "text-zinc-400 hover:text-white"
                )}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{t.label}</span>
                {t.id === "approvals" && approvals.length > 0 && (
                  <span className="px-1.5 rounded-full bg-amber-400 text-black text-[10px] font-bold">
                    {approvals.length}
                  </span>
                )}
              </button>
            );
          })}
          <button
            onClick={() => setAuthModalOpen(true)}
            title="Configure API Access Token"
            className="ml-1 px-2 py-1.5 rounded-md text-xs text-zinc-400 hover:text-white hover:bg-zinc-800/70 transition cursor-pointer"
          >
            <KeyRound className="w-3.5 h-3.5" />
          </button>
        </nav>
      </header>
      <TokenPromptModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onSaved={() => qc.invalidateQueries()}
      />

      <main className="flex-1 flex overflow-hidden">
        <WorkspaceSidebar />
        <section className="flex-1 overflow-hidden bg-[#050505]">
          {activeTab === "stream" && <ConversationPanel />}
          {activeTab === "diff" && <DiffPanel />}
          {activeTab === "approvals" && <ApprovalPanel />}
          {activeTab === "context" && <ContextObservabilityPanel />}
          {activeTab === "fleet" && <FleetPanel />}
        </section>
      </main>
    </div>
  );
}
