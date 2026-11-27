"use client";

import { ChevronDown, ChevronRight, FileCode2, Folder, FolderOpen, Loader2, Pencil } from "lucide-react";
import type { NodeRendererProps } from "react-arborist";
import { cn } from "@/shared/lib/utils";
import type { ExplorerNode } from "./useLazyFileTree";

export function makeNodeRenderer(opts: {
  activeFilePath: string | null;
  loadingDirs: Record<string, boolean>;
  onSelectDir: (dir: string) => void;
  onOpenFile: (path: string) => void;
}) {
  return function ExplorerNodeRow({ node, style }: NodeRendererProps<ExplorerNode>) {
    const isDir = node.data.isDir;
    const isActive = !isDir && opts.activeFilePath === node.id;
    const isBusy = Boolean(opts.loadingDirs[node.id]);

    return (
      <div
        style={style}
        onClick={() => {
          node.select();
          if (isDir) {
            opts.onSelectDir(node.id);
            node.toggle();
          } else {
            const dir = node.id.includes("/") ? node.id.slice(0, node.id.lastIndexOf("/")) : "";
            opts.onSelectDir(dir);
            opts.onOpenFile(node.id);
          }
        }}
        className={cn(
          "group flex items-center gap-1 pr-2 h-[26px] text-xs font-mono cursor-pointer transition select-none",
          isActive
            ? "bg-zinc-800/90 text-white font-medium"
            : node.isSelected
              ? "bg-zinc-900 text-zinc-100"
              : "text-zinc-400 hover:text-zinc-100 hover:bg-zinc-900/60"
        )}
      >
        <span className="w-3.5 h-3.5 flex items-center justify-center flex-shrink-0 text-zinc-500">
          {isDir ? (
            isBusy ? (
              <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
            ) : node.isOpen ? (
              <ChevronDown className="w-3.5 h-3.5" />
            ) : (
              <ChevronRight className="w-3.5 h-3.5" />
            )
          ) : null}
        </span>

        {isDir ? (
          node.isOpen ? (
            <FolderOpen className="w-3.5 h-3.5 text-amber-300/80 flex-shrink-0" />
          ) : (
            <Folder className="w-3.5 h-3.5 text-zinc-400 flex-shrink-0" />
          )
        ) : (
          <FileCode2 className="w-3.5 h-3.5 text-zinc-500 flex-shrink-0" />
        )}

        {node.isEditing ? (
          <input
            autoFocus
            defaultValue={node.data.name}
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => {
              if (e.key === "Escape") node.reset();
              if (e.key === "Enter") node.submit(e.currentTarget.value);
            }}
            onBlur={(e) => node.submit(e.currentTarget.value)}
            className="flex-1 bg-black border border-zinc-600 rounded px-1 py-0.5 text-[11px] text-white outline-none min-w-0"
          />
        ) : (
          <span className="truncate flex-1">{node.data.name}</span>
        )}

        {!node.isEditing && (
          <button
            type="button"
            title="Rename (F2)"
            onClick={(e) => {
              e.stopPropagation();
              void node.edit();
            }}
            className="opacity-0 group-hover:opacity-100 p-0.5 text-zinc-500 hover:text-white cursor-pointer"
          >
            <Pencil className="w-2.5 h-2.5" />
          </button>
        )}
      </div>
    );
  };
}
