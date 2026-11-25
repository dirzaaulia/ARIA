"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  FileDiff,
  GitBranch,
  Loader2,
  Send,
  ShieldAlert,
  Terminal,
  Wrench,
} from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import type { ExecutionMode } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

export function ConversationPanel() {
  const qc = useQueryClient();
  const { activeWorkspaceId, activeConversationId, setConversation, setTab, liveEvents } = useControlStore();
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState<ExecutionMode>("auto");
  const bottomRef = useRef<HTMLDivElement>(null);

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
    refetchInterval: 3000,
  });

  const { data: missions = [] } = useQuery({ queryKey: ["missions"], queryFn: ariaApi.listMissions });
  const convMissions = missions.filter((m) => m.conversation_id === activeConversationId);
  const runningMission = convMissions.find((m) => m.status === "running" || m.status === "waiting_approval");
  const missionIds = new Set(convMissions.map((m) => m.id));
  const streamEvents = liveEvents.filter((e) => missionIds.has(e.mission_id));

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, streamEvents.length]);

  const sendMut = useMutation({
    mutationFn: async () => {
      let convId = activeConversationId;
      if (!convId) {
        if (!activeWorkspaceId) throw new Error("Select or add a workspace folder first");
        const created = await ariaApi.createConversation(activeWorkspaceId, prompt.trim().slice(0, 50));
        convId = created.id;
        setConversation(activeWorkspaceId, created.id);
        qc.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
      }
      return ariaApi.sendTurn(convId, prompt.trim(), mode);
    },
    onSuccess: () => {
      setPrompt("");
      qc.invalidateQueries({ queryKey: ["messages"] });
      qc.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
      qc.invalidateQueries({ queryKey: ["missions"] });
    },
  });

  if (!activeWorkspaceId) {
    return (
      <div className="h-full flex items-center justify-center text-zinc-500 text-xs">
        Add or select a Workspace Folder on the left to start multi-conversation sessions.
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-4 py-2.5 border-b border-zinc-800/80 bg-[#08080a] flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[11px] font-mono text-zinc-500 truncate">
            {activeWorkspaceId} {activeConv ? `/ ${activeConv.id}` : "/ New Conversation"}
          </div>
          <h2 className="text-xs font-semibold text-white truncate">
            {activeConv?.title ?? "Start a new conversation thread in this workspace"}
          </h2>
        </div>

        <div className="flex items-center gap-2 flex-shrink-0">
          {activeConv?.worktree_branch && (
            <span className="px-2 py-1 rounded bg-zinc-900 border border-zinc-800 text-[10px] font-mono text-emerald-300 flex items-center gap-1">
              <GitBranch className="w-3 h-3" /> {activeConv.worktree_branch}
            </span>
          )}
          {runningMission?.status === "waiting_approval" && (
            <button
              onClick={() => setTab("approvals")}
              className="px-2.5 py-1 rounded bg-amber-400 text-black text-xs font-semibold flex items-center gap-1 cursor-pointer"
            >
              <ShieldAlert className="w-3.5 h-3.5" /> Approval Required
            </button>
          )}
          <button
            onClick={() => setTab("diff")}
            className="px-2.5 py-1 rounded bg-zinc-900 border border-zinc-700 text-xs text-zinc-200 hover:text-white flex items-center gap-1 cursor-pointer"
          >
            <FileDiff className="w-3.5 h-3.5" /> Diff
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {!messages.length && !runningMission && (
          <div className="p-6 text-center text-zinc-500 text-xs space-y-1">
            <p className="text-zinc-300 font-medium">Workspace-scoped Multi-Turn Thread</p>
            <p>
              Ask quick questions, iterate on code inside an isolated Git Worktree, and keep all
              turns persisted per conversation.
            </p>
          </div>
        )}

        {messages.map((m) => (
          <motion.div
            key={m.seq}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            className={cn(
              "rounded-lg border p-3.5 text-xs leading-relaxed",
              m.role === "user"
                ? "bg-zinc-900/70 border-zinc-700/80 ml-8 text-white"
                : "bg-zinc-950 border-zinc-800/80 mr-4 text-zinc-200"
            )}
          >
            <div className="flex items-center justify-between text-[10px] font-mono text-zinc-500 mb-1.5">
              <span className="uppercase font-semibold text-zinc-400">{m.role}</span>
              <span>{new Date(m.created_at).toLocaleTimeString()}</span>
            </div>
            <div className="whitespace-pre-wrap break-words font-sans">{m.content}</div>
            {m.role === "assistant" && typeof m.metadata?.quality_summary === "string" && m.metadata.quality_summary && (
              <div className="mt-2 pt-2 border-t border-zinc-800/80 flex items-center gap-1.5 text-[11px] font-mono text-emerald-400">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>{m.metadata.quality_summary}</span>
              </div>
            )}
          </motion.div>
        ))}

        {(runningMission || streamEvents.length > 0) && (
          <div className="rounded-lg border border-zinc-800 bg-[#070709] p-3 space-y-2 font-mono text-[11px]">
            <div className="flex items-center justify-between text-zinc-400">
              <span className="flex items-center gap-1.5 font-semibold">
                {runningMission ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-400" />
                ) : (
                  <Terminal className="w-3.5 h-3.5" />
                )}
                <span>Live Agent Execution Trace</span>
              </span>
              <span className="text-[10px] text-zinc-500">{streamEvents.length} events</span>
            </div>
            <div className="max-h-52 overflow-y-auto space-y-1">
              {streamEvents.slice(-20).map((ev, i) => (
                <div key={i} className="text-zinc-300 flex items-start gap-2">
                  <Wrench className="w-3 h-3 mt-0.5 text-zinc-500 flex-shrink-0" />
                  <span className="text-zinc-500 flex-shrink-0">{ev.kind}:</span>
                  <span className="truncate">{JSON.stringify(ev.payload)}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="p-3 border-t border-zinc-800/80 bg-[#08080a] space-y-2">
        <div className="flex items-center gap-2">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as ExecutionMode)}
            className="bg-zinc-950 border border-zinc-800 rounded px-2 py-1 text-[11px] text-zinc-300"
          >
            <option value="auto">Auto Strategy</option>
            <option value="direct">Direct (Fast)</option>
            <option value="team">Team (Plan+Code+Verify)</option>
            <option value="mission">Mission (+Approval Gate)</option>
          </select>
          <span className="text-[10px] font-mono text-zinc-500">
            Reuses thread worktree · Shift+Enter newline · Enter send
          </span>
        </div>

        <div className="flex items-end gap-2">
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                if (prompt.trim() && !sendMut.isPending) sendMut.mutate();
              }
            }}
            placeholder="Message A.R.I.A. inside this workspace thread..."
            className="flex-1 bg-zinc-950 border border-zinc-800 rounded-md px-3 py-2 text-xs text-white placeholder-zinc-600 focus:outline-none focus:border-zinc-500 resize-none"
          />
          <button
            onClick={() => sendMut.mutate()}
            disabled={!prompt.trim() || sendMut.isPending}
            className="px-4 py-2.5 rounded-md bg-white text-black text-xs font-semibold hover:bg-zinc-200 disabled:opacity-40 flex items-center gap-1.5 cursor-pointer"
          >
            <Send className="w-3.5 h-3.5" /> Send
          </button>
        </div>
      </div>
    </div>
  );
}
