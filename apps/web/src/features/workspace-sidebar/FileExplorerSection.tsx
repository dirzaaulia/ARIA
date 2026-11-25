"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileCode, FilePlus, Folder, Search } from "lucide-react";
import { useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";

export function FileExplorerSection() {
  const qc = useQueryClient();
  const { activeWorkspaceId, activeConversationId, activeFilePath, openFileInEditor } = useControlStore();
  const [filter, setFilter] = useState("");
  const [creating, setCreating] = useState(false);
  const [newPath, setNewPath] = useState("");

  const { data: tree = [], isLoading } = useQuery({
    queryKey: ["workspace-tree", activeWorkspaceId, filter],
    queryFn: () => ariaApi.getWorkspaceTree(activeWorkspaceId, filter),
    enabled: Boolean(activeWorkspaceId),
  });

  const createFileMut = useMutation({
    mutationFn: () => ariaApi.writeFile(activeWorkspaceId, newPath.trim(), "", activeConversationId),
    onSuccess: () => {
      const target = newPath.trim();
      qc.invalidateQueries({ queryKey: ["workspace-tree", activeWorkspaceId] });
      setCreating(false);
      setNewPath("");
      openFileInEditor(target);
    },
  });

  return (
    <div className="flex-1 flex flex-col min-h-0 border-t border-zinc-800/80 bg-[#070709]">
      <div className="px-3 py-2 border-b border-zinc-800/80 flex items-center justify-between">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">Explorer</span>
        {activeWorkspaceId && (
          <button
            onClick={() => setCreating((v) => !v)}
            className="text-zinc-500 hover:text-white p-0.5 rounded hover:bg-zinc-800 cursor-pointer"
            title="New File"
          >
            <FilePlus className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {creating && (
        <div className="p-2 border-b border-zinc-800 flex gap-1.5">
          <input
            placeholder="path/to/file.kt"
            value={newPath}
            onChange={(e) => setNewPath(e.target.value)}
            className="flex-1 bg-black border border-zinc-800 rounded px-2 py-1 text-[11px] font-mono"
          />
          <button
            onClick={() => createFileMut.mutate()}
            disabled={!newPath.trim() || createFileMut.isPending}
            className="px-2 py-1 rounded bg-white text-black text-[10px] font-semibold cursor-pointer"
          >
            Add
          </button>
        </div>
      )}

      <div className="px-2 py-1.5 border-b border-zinc-900">
        <div className="relative flex items-center">
          <Search className="w-3 h-3 text-zinc-600 absolute left-2" />
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter files..."
            className="w-full bg-black border border-zinc-800 rounded pl-6 pr-2 py-1 text-[11px] text-zinc-200 placeholder-zinc-600 focus:outline-none focus:border-zinc-600"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-1.5 space-y-0.5 font-mono text-[11px]">
        {!activeWorkspaceId && (
          <div className="p-3 text-zinc-600 font-sans text-xs">Select or add a workspace folder above.</div>
        )}
        {activeWorkspaceId && isLoading && (
          <div className="p-2 text-zinc-500 font-sans">Scanning workspace tree...</div>
        )}
        {tree.map((node) => {
          const depth = Math.min(node.path.split("/").length - 1, 5);
          const isSelected = !node.is_dir && activeFilePath === node.path;
          return (
            <button
              key={node.path}
              onClick={() => !node.is_dir && openFileInEditor(node.path)}
              style={{ paddingLeft: `${8 + depth * 10}px` }}
              className={cn(
                "w-full text-left py-1 pr-2 rounded flex items-center gap-1.5 truncate transition",
                node.is_dir
                  ? "text-zinc-400 cursor-default"
                  : isSelected
                    ? "bg-zinc-800 text-white cursor-pointer"
                    : "text-zinc-300 hover:bg-zinc-900 hover:text-white cursor-pointer"
              )}
              title={node.path}
            >
              {node.is_dir ? (
                <Folder className="w-3 h-3 text-zinc-500 flex-shrink-0" />
              ) : (
                <FileCode className="w-3 h-3 text-zinc-400 flex-shrink-0" />
              )}
              <span className="truncate">{node.name}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
