"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUp, CornerDownLeft, Folder, GitBranch } from "lucide-react";
import { ariaApi } from "@/shared/api/client";

interface HostDirectoryPickerProps {
  browseDir: string;
  typedPath: string;
  onTypedPathChange: (val: string) => void;
  onBrowseDirChange: (path: string) => void;
  placeholder?: string;
  listMaxHeightClass?: string;
}

export function HostDirectoryPicker({
  browseDir,
  typedPath,
  onTypedPathChange,
  onBrowseDirChange,
  placeholder = "Host path (drives or /Users/...)",
  listMaxHeightClass = "max-h-60",
}: HostDirectoryPickerProps) {
  const { data: browse } = useQuery({
    queryKey: ["browse-host", browseDir],
    queryFn: () => ariaApi.browseHost(browseDir),
  });

  const navigateTo = (target: string) => {
    onBrowseDirChange(target);
    onTypedPathChange(target);
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => navigateTo(browse?.parent ?? "")}
          className="px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs text-zinc-300 hover:text-white flex items-center gap-1 cursor-pointer"
          title="Parent folder"
        >
          <ArrowUp className="w-3.5 h-3.5" /> Up
        </button>
        <input
          value={typedPath}
          onChange={(e) => onTypedPathChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && typedPath.trim()) {
              e.preventDefault();
              onBrowseDirChange(typedPath.trim());
            }
          }}
          placeholder={browse?.current || placeholder}
          className="flex-1 bg-black border border-zinc-800 rounded px-2.5 py-1.5 text-xs font-mono text-zinc-200 focus:outline-none focus:border-zinc-500"
        />
        <button
          type="button"
          onClick={() => typedPath.trim() && onBrowseDirChange(typedPath.trim())}
          title="Navigate to typed path"
          className="px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs text-zinc-300 hover:text-white flex items-center gap-1 cursor-pointer"
        >
          <CornerDownLeft className="w-3 h-3" /> Go
        </button>
        <button
          type="button"
          onClick={() => navigateTo(browse?.home ?? "")}
          className="px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs text-zinc-400 hover:text-white cursor-pointer"
        >
          Home
        </button>
      </div>

      <div
        className={`overflow-y-auto border border-zinc-800 rounded-md bg-black divide-y divide-zinc-900 min-h-36 ${listMaxHeightClass}`}
      >
        {(browse?.entries ?? []).map((entry) => (
          <button
            type="button"
            key={entry.path}
            onClick={() => navigateTo(entry.path)}
            className="w-full px-3 py-2 text-left text-xs flex items-center justify-between hover:bg-zinc-900 cursor-pointer"
          >
            <span className="flex items-center gap-2 font-mono text-zinc-200 truncate">
              <Folder className="w-3.5 h-3.5 text-zinc-400 flex-shrink-0" />
              <span className="truncate">{entry.name}</span>
            </span>
            {entry.is_git_repo && (
              <span className="text-[10px] font-mono text-emerald-400 flex items-center gap-1">
                <GitBranch className="w-3 h-3" /> git
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}
