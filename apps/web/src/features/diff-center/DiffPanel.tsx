"use client";

import { DiffEditor } from "@monaco-editor/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, FileDiff, Trash2 } from "lucide-react";
import { useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";

function detectLang(path: string): string {
  if (path.endsWith(".py")) return "python";
  if (path.endsWith(".ts") || path.endsWith(".tsx")) return "typescript";
  if (path.endsWith(".js") || path.endsWith(".jsx")) return "javascript";
  if (path.endsWith(".kt") || path.endsWith(".kts")) return "kotlin";
  if (path.endsWith(".json")) return "json";
  return "plaintext";
}

export function DiffPanel() {
  const qc = useQueryClient();
  const { activeWorkspaceId, selectedMissionId } = useControlStore();
  const [selectedFile, setSelectedFile] = useState<string | undefined>(undefined);
  const [commitMsg, setCommitMsg] = useState("feat: apply verified A.R.I.A. mission worktree");

  const { data: diffData, isLoading } = useQuery({
    queryKey: ["diffs", selectedMissionId, activeWorkspaceId, selectedFile],
    queryFn: () =>
      selectedMissionId
        ? ariaApi.getMissionDiffs(selectedMissionId, selectedFile)
        : ariaApi.getWorkspaceDiffs(activeWorkspaceId, selectedFile),
    enabled: Boolean(selectedMissionId || activeWorkspaceId),
  });

  const mergeMut = useMutation({
    mutationFn: () => {
      if (!selectedMissionId) throw new Error("Select a mission first");
      return ariaApi.mergeMission(selectedMissionId, commitMsg);
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["diffs"] });
      qc.invalidateQueries({ queryKey: ["missions"] });
      alert(res.merged ? "Worktree merged cleanly." : res.note || res.error || "Nothing to merge.");
    },
  });

  const discardMut = useMutation({
    mutationFn: () => {
      if (!selectedMissionId) throw new Error("Select a mission first");
      return ariaApi.discardMission(selectedMissionId);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["diffs"] });
      qc.invalidateQueries({ queryKey: ["missions"] });
    },
  });

  const files = diffData?.files ?? [];
  const active = diffData?.active_diff ?? null;

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-4 py-2.5 border-b border-zinc-800/80 bg-[#08080a] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs text-zinc-300">
          <FileDiff className="w-4 h-4 text-zinc-400" />
          <span className="font-semibold">
            {selectedMissionId ? `Mission Worktree Diff (${selectedMissionId})` : "Workspace Git Diff"}
          </span>
          <span className="text-[11px] font-mono text-zinc-500">{files.length} changed</span>
        </div>

        {selectedMissionId && (
          <div className="flex items-center gap-2">
            <input
              value={commitMsg}
              onChange={(e) => setCommitMsg(e.target.value)}
              className="bg-zinc-950 border border-zinc-800 rounded px-2 py-1 text-xs font-mono w-64"
            />
            <button
              onClick={() => mergeMut.mutate()}
              disabled={mergeMut.isPending}
              className="px-2.5 py-1 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 flex items-center gap-1 cursor-pointer"
            >
              <Check className="w-3.5 h-3.5" /> Approve & Merge
            </button>
            <button
              onClick={() => discardMut.mutate()}
              disabled={discardMut.isPending}
              className="px-2.5 py-1 rounded bg-zinc-900 border border-zinc-700 text-rose-300 text-xs hover:bg-zinc-800 flex items-center gap-1 cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" /> Discard
            </button>
          </div>
        )}
      </div>

      <div className="flex-1 flex overflow-hidden">
        <div className="w-60 border-r border-zinc-800/80 bg-[#070709] overflow-y-auto p-1.5 space-y-0.5 font-mono text-[11px]">
          {!files.length && (
            <div className="p-2 text-zinc-500 font-sans">
              {isLoading ? "Loading diff..." : "Working tree clean"}
            </div>
          )}
          {files.map((f) => {
            const isCurrent = (active?.file_path ?? selectedFile) === f.path;
            return (
              <button
                key={f.path}
                onClick={() => setSelectedFile(f.path)}
                className={cn(
                  "w-full text-left px-2 py-1.5 rounded flex items-center justify-between gap-2 cursor-pointer",
                  isCurrent ? "bg-zinc-800 text-white" : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
                )}
              >
                <span className="truncate">{f.path}</span>
                <span className="text-[10px] uppercase text-amber-400 flex-shrink-0">{f.status[0]}</span>
              </button>
            );
          })}
        </div>

        <div className="flex-1 bg-black">
          <DiffEditor
            height="100%"
            theme="vs-dark"
            language={active ? detectLang(active.file_path) : "plaintext"}
            original={active?.original ?? ""}
            modified={active?.modified ?? "# Select a changed file to inspect side-by-side diff"}
            options={{ readOnly: true, renderSideBySide: true, minimap: { enabled: false }, fontSize: 12 }}
          />
        </div>
      </div>
    </div>
  );
}
