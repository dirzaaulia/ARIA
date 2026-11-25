"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, GitBranch, Play, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import type { ExecutionMode } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";

export function MissionPanel() {
  const qc = useQueryClient();
  const { activeWorkspaceId, selectedMissionId, setWorkspace, setMission, setMissionEvents } =
    useControlStore();
  const [objective, setObjective] = useState("");
  const [mode, setMode] = useState<ExecutionMode>("auto");
  const [addingWs, setAddingWs] = useState(false);
  const [wsName, setWsName] = useState("");
  const [wsPath, setWsPath] = useState("");

  const { data: workspaces = [] } = useQuery({
    queryKey: ["workspaces"],
    queryFn: ariaApi.listWorkspaces,
  });

  const { data: missions = [] } = useQuery({
    queryKey: ["missions"],
    queryFn: ariaApi.listMissions,
    refetchInterval: 4000,
  });

  useEffect(() => {
    const first = workspaces[0];
    if (!activeWorkspaceId && first) setWorkspace(first.id);
  }, [activeWorkspaceId, setWorkspace, workspaces]);

  const registerMut = useMutation({
    mutationFn: () => ariaApi.registerWorkspace(wsName.trim(), wsPath.trim()),
    onSuccess: (ws) => {
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      setWorkspace(ws.id);
      setAddingWs(false);
      setWsName("");
      setWsPath("");
    },
  });

  const dispatchMut = useMutation({
    mutationFn: () => ariaApi.dispatchMission(activeWorkspaceId, objective.trim(), mode),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["missions"] });
      setMission(m.id);
      setMissionEvents([]);
      setObjective("");
    },
  });

  const handleSelectMission = async (id: string) => {
    setMission(id);
    try {
      const evs = await ariaApi.getMissionEvents(id);
      setMissionEvents(evs);
    } catch {
      setMissionEvents([]);
    }
  };

  return (
    <aside className="w-80 border-r border-zinc-800/80 bg-[#08080a] flex flex-col h-full">
      <div className="p-3 border-b border-zinc-800/80 space-y-2">
        <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
          <span>Workspace</span>
          <button
            onClick={() => setAddingWs((v) => !v)}
            className="text-zinc-400 hover:text-white flex items-center gap-1 cursor-pointer"
          >
            <FolderPlus className="w-3.5 h-3.5" /> Add
          </button>
        </div>

        <select
          value={activeWorkspaceId}
          onChange={(e) => setWorkspace(e.target.value)}
          className="w-full bg-zinc-950 border border-zinc-800 rounded-md px-2.5 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-zinc-500"
        >
          {!workspaces.length && <option value="">No workspaces registered</option>}
          {workspaces.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name} ({w.stack})
            </option>
          ))}
        </select>

        {addingWs && (
          <div className="p-2 rounded-md bg-zinc-950 border border-zinc-800 space-y-1.5">
            <input
              placeholder="Name (e.g. LootTrack)"
              value={wsName}
              onChange={(e) => setWsName(e.target.value)}
              className="w-full bg-black border border-zinc-800 rounded px-2 py-1 text-xs"
            />
            <input
              placeholder="Local path (e.g. D:\Android\Projects\LootTrack)"
              value={wsPath}
              onChange={(e) => setWsPath(e.target.value)}
              className="w-full bg-black border border-zinc-800 rounded px-2 py-1 text-xs font-mono"
            />
            <button
              onClick={() => registerMut.mutate()}
              disabled={!wsName.trim() || !wsPath.trim() || registerMut.isPending}
              className="w-full py-1 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 disabled:opacity-40 cursor-pointer"
            >
              {registerMut.isPending ? "Registering..." : "Save Workspace"}
            </button>
          </div>
        )}
      </div>

      <div className="p-3 border-b border-zinc-800/80 space-y-2">
        <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
          <span className="flex items-center gap-1">
            <Sparkles className="w-3 h-3" /> New Mission
          </span>
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as ExecutionMode)}
            className="bg-zinc-950 border border-zinc-800 rounded px-1.5 py-0.5 text-[10px] text-zinc-300"
          >
            <option value="auto">Auto Mode</option>
            <option value="direct">Direct</option>
            <option value="team">Team</option>
            <option value="mission">Mission (+Gate)</option>
          </select>
        </div>

        <textarea
          rows={3}
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          placeholder="Describe engineering objective..."
          className="w-full bg-zinc-950 border border-zinc-800 rounded-md p-2 text-xs text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-zinc-500 resize-none"
        />

        <button
          onClick={() => dispatchMut.mutate()}
          disabled={!activeWorkspaceId || objective.trim().length < 3 || dispatchMut.isPending}
          className="w-full py-1.5 rounded-md bg-white text-black text-xs font-semibold hover:bg-zinc-200 disabled:opacity-40 flex items-center justify-center gap-1.5 cursor-pointer transition"
        >
          <Play className="w-3.5 h-3.5 fill-black" />
          {dispatchMut.isPending ? "Dispatching..." : "Launch Mission ($0)"}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        <div className="px-1.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
          Mission History ({missions.length})
        </div>
        {missions.map((m) => (
          <button
            key={m.id}
            onClick={() => handleSelectMission(m.id)}
            className={cn(
              "w-full text-left p-2 rounded-md border transition cursor-pointer",
              selectedMissionId === m.id
                ? "bg-zinc-900 border-zinc-600"
                : "bg-zinc-950/60 border-zinc-900 hover:border-zinc-800"
            )}
          >
            <div className="flex items-center justify-between text-[10px] font-mono mb-1">
              <span className="text-zinc-400 uppercase">{m.mode}</span>
              <span
                className={cn(
                  "px-1.5 py-0.5 rounded font-semibold",
                  m.status === "completed" && "text-emerald-400 bg-emerald-950/60",
                  m.status === "waiting_approval" && "text-amber-300 bg-amber-950/60",
                  m.status === "failed" && "text-rose-400 bg-rose-950/60",
                  (m.status === "running" || m.status === "pending") && "text-sky-300 bg-sky-950/60"
                )}
              >
                {m.status}
              </span>
            </div>
            <p className="text-xs text-zinc-200 line-clamp-2">{m.objective}</p>
            {m.worktree_branch && (
              <div className="mt-1 flex items-center gap-1 text-[10px] font-mono text-zinc-500 truncate">
                <GitBranch className="w-3 h-3 flex-shrink-0" />
                <span className="truncate">{m.worktree_branch}</span>
              </div>
            )}
          </button>
        ))}
      </div>
    </aside>
  );
}
