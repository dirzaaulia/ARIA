"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronRight,
  Folder,
  FolderPlus,
  GitBranch,
  MessageSquare,
  Plus,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import type { Conversation, Workspace } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { FileExplorerSection } from "./FileExplorerSection";
import { WorkspaceManagerModal } from "./WorkspaceManagerModal";

export function WorkspaceSidebar() {
  const qc = useQueryClient();
  const { activeWorkspaceId, activeConversationId, setWorkspace, setConversation } = useControlStore();
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [modalOpen, setModalOpen] = useState(false);

  const { data: workspaces = [] } = useQuery({
    queryKey: ["workspaces"],
    queryFn: ariaApi.listWorkspaces,
  });

  const convQueries = useQueries({
    queries: workspaces.map((ws) => ({
      queryKey: ["conversations", ws.id],
      queryFn: () => ariaApi.listConversations(ws.id),
      refetchInterval: 6000,
    })),
  });

  useEffect(() => {
    const firstWs = workspaces[0];
    if (!activeWorkspaceId && firstWs) setWorkspace(firstWs.id);
  }, [activeWorkspaceId, setWorkspace, workspaces]);

  const handleWorkspaceReady = async (ws: Workspace) => {
    qc.setQueryData<Workspace[]>(["workspaces"], (prev = []) => {
      const filtered = prev.filter((item) => item.id !== ws.id && item.path !== ws.path);
      return [...filtered, ws].sort((a, b) => a.name.localeCompare(b.name));
    });
    await qc.invalidateQueries({ queryKey: ["workspaces"] });
    setCollapsed((prev) => ({ ...prev, [ws.id]: false }));
    try {
      const existing = await ariaApi.listConversations(ws.id);
      const firstConv = existing[0];
      if (firstConv) {
        qc.setQueryData(["conversations", ws.id], existing);
        setConversation(ws.id, firstConv.id);
        return;
      }
      const conv = await ariaApi.createConversation(ws.id, "New Thread");
      qc.setQueryData<Conversation[]>(["conversations", ws.id], [conv]);
      await qc.invalidateQueries({ queryKey: ["conversations", ws.id] });
      setConversation(ws.id, conv.id);
    } catch {
      setWorkspace(ws.id);
    }
  };

  const createConvMut = useMutation({
    mutationFn: (wsId: string) => ariaApi.createConversation(wsId, "New Thread"),
    onSuccess: (conv) => {
      qc.invalidateQueries({ queryKey: ["conversations", conv.workspace_id] });
      setCollapsed((prev) => ({ ...prev, [conv.workspace_id]: false }));
      setConversation(conv.workspace_id, conv.id);
    },
  });

  const deleteConvMut = useMutation({
    mutationFn: ({ id }: { id: string; wsId: string }) => ariaApi.deleteConversation(id),
    onSuccess: (_res, vars) => {
      qc.invalidateQueries({ queryKey: ["conversations", vars.wsId] });
      if (activeConversationId === vars.id) setConversation(vars.wsId, null);
    },
  });

  const removeWsMut = useMutation({
    mutationFn: (wsId: string) => ariaApi.deleteWorkspace(wsId),
    onSuccess: (_res, wsId) => {
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      if (activeWorkspaceId === wsId) setConversation("", null);
    },
  });

  return (
    <>
      <aside className="w-80 border-r border-zinc-800/80 bg-[#08080a] flex flex-col h-full select-none">
        <div className="max-h-[48%] flex flex-col min-h-36">
          <div className="px-3 py-2 border-b border-zinc-800/80 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Workspaces & Threads
            </span>
            <button
              onClick={() => setModalOpen(true)}
              className="px-2 py-0.5 rounded border border-zinc-800 bg-zinc-950 hover:bg-zinc-800 text-zinc-200 text-[11px] flex items-center gap-1 cursor-pointer"
            >
              <FolderPlus className="w-3 h-3" /> + Add
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-1.5 space-y-1.5">
            {!workspaces.length && (
              <div className="p-4 text-center text-xs text-zinc-500">
                No workspace folders yet. Click <span className="text-zinc-300 font-medium">+ Add</span> above
                to open a local folder or clone a repository.
              </div>
            )}

            {workspaces.map((ws: Workspace, idx: number) => {
              const isExpanded = !collapsed[ws.id];
              const isWsActive = activeWorkspaceId === ws.id;
              const convs: Conversation[] = convQueries[idx]?.data ?? [];

              return (
                <div key={ws.id} className="space-y-0.5">
                  <div
                    className={cn(
                      "group flex items-center justify-between px-2 py-1.5 rounded-md cursor-pointer transition",
                      isWsActive ? "bg-zinc-900/90 text-white" : "text-zinc-300 hover:bg-zinc-900/40"
                    )}
                  >
                    <button
                      onClick={() => {
                        setWorkspace(ws.id);
                        setCollapsed((p) => ({ ...p, [ws.id]: !p[ws.id] }));
                      }}
                      className="flex items-center gap-1.5 truncate flex-1 text-left cursor-pointer"
                    >
                      {isExpanded ? (
                        <ChevronDown className="w-3.5 h-3.5 text-zinc-500 flex-shrink-0" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5 text-zinc-500 flex-shrink-0" />
                      )}
                      <Folder className="w-3.5 h-3.5 text-zinc-300 flex-shrink-0" />
                      <span className="text-xs font-semibold truncate">{ws.name}</span>
                      <span className="text-[9px] font-mono text-zinc-500 uppercase">{ws.stack}</span>
                    </button>

                    <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition">
                      <button
                        onClick={() => createConvMut.mutate(ws.id)}
                        title={`New thread in ${ws.name}`}
                        className="p-1 text-zinc-400 hover:text-white rounded hover:bg-zinc-800 cursor-pointer"
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={() => removeWsMut.mutate(ws.id)}
                        title="Remove workspace from A.R.I.A."
                        className="p-1 text-zinc-500 hover:text-rose-400 rounded hover:bg-zinc-800 cursor-pointer"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="pl-5 space-y-0.5">
                      {!convs.length && (
                        <button
                          onClick={() => createConvMut.mutate(ws.id)}
                          className="w-full text-left px-2 py-1 text-[11px] text-zinc-500 hover:text-zinc-200 cursor-pointer"
                        >
                          + Start first thread in {ws.name}
                        </button>
                      )}
                      {convs.map((c) => {
                        const active = activeConversationId === c.id;
                        return (
                          <div
                            key={c.id}
                            className={cn(
                              "group/t flex items-center justify-between px-2 py-1.5 rounded text-xs cursor-pointer transition",
                              active
                                ? "bg-zinc-800/90 text-white border-l-2 border-white"
                                : "text-zinc-400 hover:bg-zinc-900/70 hover:text-zinc-200"
                            )}
                          >
                            <button
                              onClick={() => setConversation(ws.id, c.id)}
                              className="flex items-center gap-1.5 truncate flex-1 text-left cursor-pointer"
                            >
                              <MessageSquare className="w-3 h-3 flex-shrink-0 text-zinc-500" />
                              <span className="truncate">{c.title}</span>
                              {c.worktree_branch && c.worktree_branch.startsWith("aria/") && (
                                <GitBranch className="w-2.5 h-2.5 text-emerald-400 flex-shrink-0" />
                              )}
                            </button>
                            <button
                              onClick={() => deleteConvMut.mutate({ id: c.id, wsId: ws.id })}
                              title="Delete thread"
                              className="opacity-0 group-hover/t:opacity-100 p-0.5 text-zinc-500 hover:text-rose-400 cursor-pointer"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <FileExplorerSection />
      </aside>

      <WorkspaceManagerModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onWorkspaceReady={handleWorkspaceReady}
      />
    </>
  );
}
