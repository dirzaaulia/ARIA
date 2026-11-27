"use client";

import { FilePlus2, FolderPlus, RefreshCw, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Tree, type TreeApi } from "react-arborist";
import { useControlStore } from "@/entities/control-plane/store";
import { cn } from "@/shared/lib/utils";
import { makeNodeRenderer } from "./ExplorerNodeRow";
import { type ExplorerNode, useLazyFileTree } from "./useLazyFileTree";

export function FileExplorerSection() {
  const { activeWorkspaceId, activeConversationId, activeFilePath, openFileInEditor } = useControlStore();
  const [query, setQuery] = useState("");
  const [creatingMode, setCreatingMode] = useState<"file" | "folder" | null>(null);
  const [newPathInput, setNewPathInput] = useState("");
  const [selectedDir, setSelectedDir] = useState("");
  const [size, setSize] = useState({ width: 300, height: 220 });
  const containerRef = useRef<HTMLDivElement>(null);
  const treeRef = useRef<TreeApi<ExplorerNode>>(null);

  const { nodes, loading, loadingDirs, refreshRoot, loadChildren, createEntry, renameEntry } =
    useLazyFileTree(activeWorkspaceId, activeConversationId, query);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect && rect.height > 40) {
        setSize({ width: Math.floor(rect.width), height: Math.floor(rect.height) });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const NodeRenderer = useMemo(
    () =>
      makeNodeRenderer({
        activeFilePath,
        loadingDirs,
        onSelectDir: setSelectedDir,
        onOpenFile: openFileInEditor,
      }),
    [activeFilePath, loadingDirs, openFileInEditor]
  );

  const startCreate = (kind: "file" | "folder") => {
    setCreatingMode(kind);
    setNewPathInput(selectedDir ? `${selectedDir}/` : "");
  };

  const submitCreate = async () => {
    const rel = newPathInput.trim().replace(/^\/+/, "");
    if (!rel || !creatingMode) return;
    const isDir = creatingMode === "folder";
    await createEntry(rel, isDir);
    setCreatingMode(null);
    setNewPathInput("");
    if (!isDir) openFileInEditor(rel);
  };

  return (
    <div className="flex-1 min-h-40 flex flex-col border-t border-zinc-800/80 overflow-hidden">
      <div className="px-3 py-1.5 flex items-center justify-between gap-2 bg-[#070709]">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 truncate">
          Explorer
        </span>
        {activeWorkspaceId && (
          <div className="flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => startCreate("file")}
              title="New File"
              className="p-1 rounded text-zinc-400 hover:text-white hover:bg-zinc-800 cursor-pointer"
            >
              <FilePlus2 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => startCreate("folder")}
              title="New Folder"
              className="p-1 rounded text-zinc-400 hover:text-white hover:bg-zinc-800 cursor-pointer"
            >
              <FolderPlus className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => void refreshRoot()}
              title="Refresh Explorer"
              className="p-1 rounded text-zinc-400 hover:text-white hover:bg-zinc-800 cursor-pointer"
            >
              <RefreshCw className={cn("w-3 h-3", loading && "animate-spin")} />
            </button>
          </div>
        )}
      </div>

      {activeWorkspaceId && (
        <div className="px-2 pb-1.5 space-y-1">
          <div className="relative">
            <Search className="w-3 h-3 text-zinc-500 absolute left-2 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search files..."
              className="w-full bg-black border border-zinc-800 rounded pl-6 pr-2 py-1 text-[11px] font-mono text-zinc-200 placeholder-zinc-600 focus:outline-none focus:border-zinc-600"
            />
          </div>

          {creatingMode && (
            <div className="flex items-center gap-1">
              <input
                autoFocus
                value={newPathInput}
                onChange={(e) => setNewPathInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void submitCreate();
                  if (e.key === "Escape") setCreatingMode(null);
                }}
                placeholder={creatingMode === "folder" ? "dir/name" : "dir/file.ts"}
                className="flex-1 bg-black border border-zinc-600 rounded px-2 py-1 text-[11px] font-mono text-white outline-none"
              />
              <button
                type="button"
                onClick={() => void submitCreate()}
                className="px-2 py-1 rounded bg-white text-black text-[10px] font-semibold cursor-pointer"
              >
                Add
              </button>
            </div>
          )}
        </div>
      )}

      <div ref={containerRef} className="flex-1 overflow-hidden">
        {!activeWorkspaceId ? (
          <div className="p-4 text-[11px] text-zinc-600 text-center">Select a workspace to browse files.</div>
        ) : (
          <Tree<ExplorerNode>
            key={`${activeWorkspaceId}-${query.trim() ? "search" : "tree"}`}
            ref={treeRef}
            data={nodes}
            width={size.width}
            height={size.height}
            rowHeight={26}
            indent={14}
            overscanCount={8}
            openByDefault={Boolean(query.trim())}
            disableDrag
            disableDrop
            onToggle={(id) => void loadChildren(id)}
            onActivate={(node) => {
              if (!node.data.isDir) openFileInEditor(node.id);
            }}
            onRename={({ id, name }) => renameEntry(id, name)}
          >
            {NodeRenderer}
          </Tree>
        )}
      </div>
    </div>
  );
}
