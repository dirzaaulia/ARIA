"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Check, Folder, GitBranch, GitCommit, X } from "lucide-react";
import { useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";

export function WorkspaceManagerModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { setWorkspace } = useControlStore();
  const [tab, setTab] = useState<"browse" | "clone">("browse");
  const [browsePath, setBrowsePath] = useState("");
  const [wsName, setWsName] = useState("");
  const [repoUrl, setRepoUrl] = useState("");
  const [cloneParent, setCloneParent] = useState("");
  const [cloneName, setCloneName] = useState("");
  const [cloneUser, setCloneUser] = useState("");
  const [cloneToken, setCloneToken] = useState("");
  const [errMsg, setErrMsg] = useState("");

  const { data: browse } = useQuery({
    queryKey: ["browse-host", browsePath],
    queryFn: () => ariaApi.browseHost(browsePath),
    enabled: open,
  });

  const registerMut = useMutation({
    mutationFn: ({ name, path }: { name: string; path: string }) => ariaApi.registerWorkspace(name, path),
    onSuccess: (ws) => {
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      setWorkspace(ws.id);
      setErrMsg("");
      onClose();
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const cloneMut = useMutation({
    mutationFn: () =>
      ariaApi.cloneWorkspace(
        repoUrl.trim(),
        cloneParent.trim() || browse?.home || ".",
        cloneName.trim(),
        cloneUser.trim(),
        cloneToken.trim()
      ),
    onSuccess: (ws) => {
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      setWorkspace(ws.id);
      setErrMsg("");
      onClose();
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  if (!open) return null;

  const currentDir = browse?.current ?? "";
  const defaultName =
    wsName.trim() || currentDir.split(/[\\/]/).filter(Boolean).at(-1) || "Project";

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl bg-[#09090b] border border-zinc-800 rounded-xl shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
        <div className="px-4 py-3 border-b border-zinc-800 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-white">
            Open or Clone Workspace Folder
          </span>
          <button onClick={onClose} className="text-zinc-500 hover:text-white cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-4 pt-2.5 border-b border-zinc-800 flex gap-2">
          <button
            onClick={() => { setTab("browse"); setErrMsg(""); }}
            className={cn(
              "px-3 py-1.5 text-xs rounded-t-md border-b-2 cursor-pointer",
              tab === "browse" ? "border-white text-white font-semibold" : "border-transparent text-zinc-500"
            )}
          >
            Host Folder Browser
          </button>
          <button
            onClick={() => { setTab("clone"); setErrMsg(""); }}
            className={cn(
              "px-3 py-1.5 text-xs rounded-t-md border-b-2 cursor-pointer",
              tab === "clone" ? "border-white text-white font-semibold" : "border-transparent text-zinc-500"
            )}
          >
            Clone Git Repository
          </button>
        </div>

        {errMsg && (
          <div className="mx-4 mt-3 p-2 rounded bg-rose-950/60 border border-rose-800 text-xs text-rose-200">
            {errMsg}
          </div>
        )}

        {tab === "browse" ? (
          <div className="p-4 flex-1 flex flex-col gap-3 overflow-hidden">
            <div className="flex items-center gap-2">
              <button
                onClick={() => setBrowsePath(browse?.parent ?? "")}
                className="px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs text-zinc-300 hover:text-white flex items-center gap-1 cursor-pointer"
                title="Parent folder"
              >
                <ArrowUp className="w-3.5 h-3.5" /> Up
              </button>
              <input
                value={browsePath || currentDir}
                onChange={(e) => setBrowsePath(e.target.value)}
                placeholder="Host path (drives or /Users/...)"
                className="flex-1 bg-black border border-zinc-800 rounded px-2.5 py-1.5 text-xs font-mono text-zinc-200"
              />
              <button
                onClick={() => setBrowsePath(browse?.home ?? "")}
                className="px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs text-zinc-400 hover:text-white cursor-pointer"
              >
                Home
              </button>
            </div>

            <div className="flex-1 overflow-y-auto border border-zinc-800 rounded-md bg-black divide-y divide-zinc-900 min-h-48 max-h-64">
              {(browse?.entries ?? []).map((entry) => (
                <button
                  key={entry.path}
                  onClick={() => setBrowsePath(entry.path)}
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

            <div className="flex items-center gap-2 pt-1">
              <input
                value={wsName}
                onChange={(e) => setWsName(e.target.value)}
                placeholder={`Label (default: ${defaultName})`}
                className="w-48 bg-black border border-zinc-800 rounded px-2.5 py-1.5 text-xs"
              />
              <button
                onClick={() => registerMut.mutate({ name: defaultName, path: currentDir })}
                disabled={!currentDir || registerMut.isPending}
                className="flex-1 py-1.5 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 disabled:opacity-40 flex items-center justify-center gap-1.5 cursor-pointer"
              >
                <Check className="w-3.5 h-3.5" />
                {registerMut.isPending ? "Opening..." : `Open "${defaultName}"`}
              </button>
            </div>
          </div>
        ) : (
          <div className="p-4 space-y-2.5 text-xs">
            <input
              placeholder="HTTPS Repo URL (https://github.com/org/repo.git)"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              className="w-full bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
            />
            <input
              placeholder={`Target parent folder (default: ${browse?.home ?? "~"})`}
              value={cloneParent}
              onChange={(e) => setCloneParent(e.target.value)}
              className="w-full bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                placeholder="Folder name (optional)"
                value={cloneName}
                onChange={(e) => setCloneName(e.target.value)}
                className="bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
              />
              <input
                placeholder="Username (if Bitbucket/private)"
                value={cloneUser}
                onChange={(e) => setCloneUser(e.target.value)}
                className="bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
              />
            </div>
            <input
              type="password"
              placeholder="Personal Access Token / App Password (optional)"
              value={cloneToken}
              onChange={(e) => setCloneToken(e.target.value)}
              className="w-full bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
            />
            <button
              onClick={() => cloneMut.mutate()}
              disabled={!repoUrl.trim() || cloneMut.isPending}
              className="w-full py-2 rounded bg-white text-black font-semibold hover:bg-zinc-200 disabled:opacity-40 flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <GitCommit className="w-3.5 h-3.5" />
              {cloneMut.isPending ? "Cloning..." : "Clone & Open Workspace"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
