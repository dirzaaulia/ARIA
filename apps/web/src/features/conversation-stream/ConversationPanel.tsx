"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, FileDiff, GitBranch, Loader2, ShieldAlert, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import type { EnginePreference, ExecutionMode } from "@/shared/api/types";
import { CollapsibleResponseBody } from "./CollapsibleResponseBody";
import { ConversationMessageCard } from "./ConversationMessageCard";
import { InlineApprovalStrip } from "./InlineApprovalStrip";
import { PromptComposer } from "./PromptComposer";
import { TurnProcessAccordion } from "./TurnProcessAccordion";
import { useVoiceSpeech } from "./useVoiceSpeech";
import { VoiceLiveModal } from "./VoiceLiveModal";

export function ConversationPanel() {
  const qc = useQueryClient();
  const { activeWorkspaceId, activeConversationId, setConversation, setTab, liveTextByMission } =
    useControlStore();
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState<ExecutionMode>("auto");
  const [engine, setEngine] = useState<EnginePreference>("auto");
  const [autoSpeak, setAutoSpeak] = useState(false);
  const [voiceModalOpen, setVoiceModalOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const lastSpokenSeq = useRef<number>(0);

  const tts = useVoiceSpeech();

  const { data: convs = [] } = useQuery({
    queryKey: ["conversations", activeWorkspaceId],
    queryFn: () => ariaApi.listConversations(activeWorkspaceId),
    enabled: Boolean(activeWorkspaceId),
  });
  const activeConv = convs.find((c) => c.id === activeConversationId) ?? null;

  const { data: messages = [] } = useQuery({
    queryKey: ["messages", activeConversationId],
    queryFn: () => ariaApi.listMessages(activeConversationId!),
    enabled: Boolean(activeConversationId),
    refetchInterval: 2500,
  });

  const { data: missions = [] } = useQuery({
    queryKey: ["missions"],
    queryFn: ariaApi.listMissions,
    refetchInterval: 2500,
  });

  const convMissions = missions.filter((m) => m.conversation_id === activeConversationId);
  const runningMission = convMissions.find((m) => m.status === "running" || m.status === "waiting_approval");
  const liveText = runningMission ? liveTextByMission[runningMission.id] ?? "" : "";
  const latestAssistant = [...messages].reverse().find((m) => m.role === "assistant");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, liveText.length, runningMission?.id]);

  useEffect(() => {
    if (autoSpeak && latestAssistant && latestAssistant.seq > lastSpokenSeq.current) {
      lastSpokenSeq.current = latestAssistant.seq;
      void tts.speakText(latestAssistant.content);
    } else if (latestAssistant) {
      lastSpokenSeq.current = latestAssistant.seq;
    }
  }, [autoSpeak, latestAssistant, tts]);

  const sendMut = useMutation({
    mutationFn: async (overrideText?: string) => {
      const text = (overrideText ?? prompt).trim();
      if (!text) throw new Error("Empty prompt");
      let convId = activeConversationId;
      if (!convId) {
        if (!activeWorkspaceId) throw new Error("Select or add a workspace folder first");
        const created = await ariaApi.createConversation(activeWorkspaceId, text.slice(0, 50));
        convId = created.id;
        setConversation(activeWorkspaceId, created.id);
        qc.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
      }
      return ariaApi.sendTurn(convId, text, mode, engine);
    },
    onSuccess: (_res, overrideText) => {
      if (!overrideText) setPrompt("");
      qc.invalidateQueries({ queryKey: ["messages"] });
      qc.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
      qc.invalidateQueries({ queryKey: ["missions"] });
    },
  });

  const cancelMut = useMutation({
    mutationFn: (missionId: string) => ariaApi.cancelMission(missionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["missions"] });
      qc.invalidateQueries({ queryKey: ["messages"] });
    },
  });

  const compactMut = useMutation({
    mutationFn: () => ariaApi.compactConversation(activeConversationId!),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["messages", activeConversationId] });
    },
  });

  const actionError = sendMut.error ?? cancelMut.error ?? compactMut.error;

  if (!activeWorkspaceId) {
    return (
      <div className="h-full flex items-center justify-center text-zinc-400 text-xs">
        Add or select a Workspace Folder on the left to start chatting.
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-4 py-2 border-b border-zinc-800/80 bg-[#08080a] flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[10px] font-mono text-zinc-400 truncate">
            {activeWorkspaceId} {activeConv ? `/ ${activeConv.id}` : "/ New Thread"}
          </div>
          <h2 className="text-xs font-semibold text-white truncate">
            {activeConv?.title ?? "Start a new conversation thread"}
          </h2>
        </div>

        <div className="flex items-center gap-2 flex-shrink-0">
          {activeConv?.worktree_branch && (
            <span className="px-2 py-0.5 rounded bg-zinc-900 border border-zinc-800 text-[10px] font-mono text-emerald-300 flex items-center gap-1">
              <GitBranch className="w-3 h-3" /> {activeConv.worktree_branch}
            </span>
          )}
          {runningMission?.status === "waiting_approval" && (
            <span className="px-2 py-0.5 rounded bg-amber-400/90 text-black text-[11px] font-semibold flex items-center gap-1">
              <ShieldAlert className="w-3 h-3" /> Approval Pending
            </span>
          )}
          <button
            onClick={() => setTab("diff")}
            className="px-2 py-1 rounded bg-zinc-900 border border-zinc-800 text-[11px] text-zinc-300 hover:text-white flex items-center gap-1 cursor-pointer"
          >
            <FileDiff className="w-3.5 h-3.5" /> Diff
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4">
        <div className="max-w-3xl mx-auto space-y-4">
          {!messages.length && !runningMission && (
            <div className="py-12 text-center text-zinc-400 text-xs space-y-1">
              <p className="text-zinc-300 font-medium">A.R.I.A. Workspace Thread</p>
              <p>Read-only exploration auto-runs cleanly; code edits stay isolated in Git Worktrees.</p>
            </div>
          )}

          {messages.map((m) => (
            <ConversationMessageCard
              key={m.seq}
              message={m}
              isSpeaking={tts.speaking}
              onToggleSpeak={(txt) => (tts.speaking ? tts.stopSpeaking() : void tts.speakText(txt))}
            />
          ))}

          {runningMission && (
            <div className="rounded-xl border border-zinc-800/90 bg-[#08080b] px-3.5 py-2.5 text-zinc-200">
              <div className="flex items-center justify-between gap-2 mb-2 text-[10px] font-mono text-zinc-400">
                <span className="flex items-center gap-1.5 uppercase font-semibold">
                  <Loader2 className="w-3 h-3 animate-spin text-sky-400" />
                  <span>assistant · streaming</span>
                </span>
                <div className="flex items-center gap-2">
                  <span className="text-zinc-400">{runningMission.status}</span>
                  <button
                    type="button"
                    onClick={() => cancelMut.mutate(runningMission.id)}
                    disabled={cancelMut.isPending}
                    className="px-2 py-0.5 rounded bg-rose-950/80 hover:bg-rose-900 text-rose-200 border border-rose-800/60 flex items-center gap-1 cursor-pointer disabled:opacity-50"
                  >
                    <Square className="w-2.5 h-2.5 fill-current" /> Stop
                  </button>
                </div>
              </div>

              <TurnProcessAccordion
                missionId={runningMission.id}
                conversationId={activeConversationId}
                isRunning
              />

              {liveText ? (
                <CollapsibleResponseBody content={liveText} isStreaming />
              ) : (
                <p className="text-xs text-zinc-400 italic">A.R.I.A. is working...</p>
              )}
            </div>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      {actionError && (
        <div className="mx-4 mb-2 px-3 py-2 rounded-lg border border-rose-900/70 bg-rose-950/40 text-xs text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-3.5 h-3.5 text-rose-400 flex-shrink-0" />
          <span className="truncate">{actionError.message}</span>
        </div>
      )}

      <InlineApprovalStrip missionId={runningMission?.id} />

      <PromptComposer
        prompt={prompt}
        onPromptChange={setPrompt}
        mode={mode}
        onModeChange={setMode}
        engine={engine}
        onEngineChange={setEngine}
        autoSpeak={autoSpeak}
        onToggleAutoSpeak={() => setAutoSpeak((v) => !v)}
        onOpenVoiceModal={() => setVoiceModalOpen(true)}
        onCompact={activeConversationId ? () => compactMut.mutate() : undefined}
        isCompacting={compactMut.isPending}
        onSubmit={() => sendMut.mutate(undefined)}
        isSending={sendMut.isPending}
      />

      <VoiceLiveModal
        open={voiceModalOpen}
        onClose={() => setVoiceModalOpen(false)}
        onSendVoicePrompt={(txt) => sendMut.mutate(txt)}
        isProcessing={Boolean(runningMission) || sendMut.isPending}
        latestAssistantReply={latestAssistant?.content ?? ""}
      />
    </div>
  );
}
