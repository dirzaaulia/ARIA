"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Bot, FileDiff, ShieldAlert, ShieldCheck, Terminal } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { type ControlTab, useControlStore } from "@/entities/control-plane/store";
import { AcpAccountSwitcher } from "@/features/agent-fleet/AcpAccountSwitcher";
import { FleetPanel } from "@/features/agent-fleet/FleetPanel";
import { ApprovalPanel } from "@/features/approval-center/ApprovalPanel";
import { ContextObservabilityPanel } from "@/features/context-inspector/ContextObservabilityPanel";
import { ConversationPanel } from "@/features/conversation-stream/ConversationPanel";
import { DiffPanel } from "@/features/diff-center/DiffPanel";
import { WorkspaceSidebar } from "@/features/workspace-sidebar/WorkspaceSidebar";
import {
  ariaApi,
  createEventSocket,
  isAllowedLocalBase,
  registerAuthHandler,
  setApiBaseUrl,
  setApiToken,
} from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";
import { HeaderSystemMenu } from "@/shared/ui/HeaderSystemMenu";
import { HostTargetSwitcher } from "@/shared/ui/HostTargetSwitcher";
import { LocalDiagnosticWizard } from "@/shared/ui/LocalDiagnosticWizard";
import { TokenPromptModal } from "@/shared/ui/TokenPromptModal";
import { useAutoLocalDiagnosis } from "@/shared/ui/useAutoLocalDiagnosis";

const TABS: Array<{ id: ControlTab; label: string; icon: typeof Terminal }> = [
  { id: "stream", label: "Conversation", icon: Terminal },
  { id: "diff", label: "Code & Diff", icon: FileDiff },
  { id: "approvals", label: "Approvals", icon: ShieldAlert },
  { id: "context", label: "Context & OTel", icon: Activity },
  { id: "fleet", label: "Agent Fleet ($0)", icon: Bot },
];

export default function ControlCenterPage() {
  const qc = useQueryClient();
  const [hostEpoch, setHostEpoch] = useState(0);
  const [diagOpen, setDiagOpen] = useState(false);
  const {
    activeTab,
    setTab,
    setWorkspace,
    pushEvent,
    wsStatus,
    setWsStatus,
    authModalOpen,
    setAuthModalOpen,
  } = useControlStore();

  const handleHostChanged = useCallback(() => {
    setAuthModalOpen(false);
    setWorkspace("");
    setHostEpoch((n) => n + 1);
    qc.clear();
  }, [qc, setAuthModalOpen, setWorkspace]);

  const openWizard = useCallback(() => setDiagOpen(true), []);
  useAutoLocalDiagnosis({ onOpenWizard: openWizard, onConnected: handleHostChanged });

  const { data: approvals = [] } = useQuery({
    queryKey: ["approvals", hostEpoch],
    queryFn: ariaApi.listApprovals,
    refetchInterval: 4000,
  });

  const { data: fleet } = useQuery({
    queryKey: ["fleet", hostEpoch],
    queryFn: ariaApi.getFleet,
    staleTime: 30000,
  });

  useEffect(() => {
    registerAuthHandler(() => setAuthModalOpen(true));
    const params = new URLSearchParams(window.location.search);
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const localBase = hashParams.get("local") ?? params.get("local");
    const token = hashParams.get("token") ?? params.get("token");
    if (localBase && isAllowedLocalBase(localBase)) {
      setApiBaseUrl(localBase);
      if (token) setApiToken(token);
      window.history.replaceState({}, "", window.location.pathname);
      setAuthModalOpen(false);
      setWorkspace("");
      setHostEpoch((n) => n + 1);
      qc.clear();
      return;
    }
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
  }, [qc, setAuthModalOpen, setWorkspace]);

  useEffect(() => {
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
          qc.invalidateQueries({ queryKey: ["acp-profiles"] });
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
  }, [hostEpoch, pushEvent, qc, setWsStatus]);

  return (
    <div className="h-screen w-screen flex flex-col bg-[#050505] text-zinc-100 overflow-hidden">
      <header className="h-12 px-4 border-b border-teal-950/70 bg-[#060a0c]/95 backdrop-blur-sm flex items-center justify-between gap-3 flex-shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            title={`Stream: ${wsStatus}`}
            className={cn(
              "w-2 h-2 rounded-full flex-shrink-0",
              wsStatus === "connected"
                ? "bg-teal-400 shadow-[0_0_8px_rgba(45,212,191,0.7)]"
                : wsStatus === "reconnecting"
                  ? "bg-amber-400 animate-pulse"
                  : "bg-zinc-600"
            )}
          />
          <span className="text-xs font-mono font-bold tracking-[0.22em] uppercase text-teal-100">
            A.R.I.A.
          </span>
          <span className="hidden sm:inline-block h-3.5 w-px bg-zinc-800" />
          <HostTargetSwitcher
            hostEpoch={hostEpoch}
            onHostChanged={handleHostChanged}
            onOpenWizard={openWizard}
          />
          {fleet?.privacy?.work_privacy_mode && (
            <span
              title={`Work Privacy Mode ON · Local DB only · Allowed: ${fleet.privacy.allowed_providers.join(", ")}`}
              className="px-2 py-0.5 rounded bg-teal-950/70 border border-teal-700/60 text-[10px] font-mono font-semibold text-teal-300 inline-flex items-center gap-1"
            >
              <ShieldCheck className="w-3 h-3" /> {fleet.privacy.strict_local_only ? "STRICT OFFLINE" : "WORK SAFE"}
            </span>
          )}
        </div>

        <nav className="flex items-center gap-0.5 bg-zinc-950/80 border border-zinc-800/80 rounded-lg p-0.5">
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={cn(
                  "px-2.5 py-1 rounded-md text-[11px] font-mono flex items-center gap-1.5 transition cursor-pointer",
                  active
                    ? "bg-teal-950/70 text-teal-200 border border-teal-700/50 shadow-sm"
                    : "text-zinc-400 hover:text-zinc-100 border border-transparent"
                )}
              >
                <Icon className={cn("w-3.5 h-3.5", active && "text-teal-300")} />
                <span className="hidden md:inline">{t.label}</span>
                {t.id === "approvals" && approvals.length > 0 && (
                  <span className="px-1.5 rounded-full bg-amber-400 text-black text-[10px] font-bold">
                    {approvals.length}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2 flex-shrink-0">
          <AcpAccountSwitcher />
          <HeaderSystemMenu
            wsStatus={wsStatus}
            workPrivacy={fleet?.privacy}
            onOpenDiagnose={() => setDiagOpen(true)}
            onOpenToken={() => setAuthModalOpen(true)}
          />
        </div>
      </header>
      <TokenPromptModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onSaved={() => {
          setHostEpoch((n) => n + 1);
          qc.invalidateQueries();
        }}
      />
      <LocalDiagnosticWizard
        open={diagOpen}
        onClose={() => setDiagOpen(false)}
        onConnected={handleHostChanged}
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
