"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, FolderOpen, GitCommit, X } from "lucide-react";
import { useEffect, useState } from "react";
import { ariaApi, isLocalDirectMode } from "@/shared/api/client";
import type { GitHubRepoItem } from "@/shared/api/opsTypes";
import type { Workspace } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { GitHubRepoPicker } from "./GitHubRepoPicker";
import { HostDirectoryPicker } from "./HostDirectoryPicker";

interface WorkspaceManagerModalProps {
  open: boolean;
  onClose: () => void;
  onWorkspaceReady: (ws: Workspace) => void;
}

export function WorkspaceManagerModal({ open, onClose, onWorkspaceReady }: WorkspaceManagerModalProps) {
  const [tab, setTab] = useState<"browse" | "clone">(isLocalDirectMode() ? "browse" : "clone");
  const [browseDir, setBrowseDir] = useState("");
  const [typedPath, setTypedPath] = useState("");
  const [wsName, setWsName] = useState("");
  const [repoUrl, setRepoUrl] = useState("");
  const [cloneParent, setCloneParent] = useState("");
  const [cloneBrowseDir, setCloneBrowseDir] = useState("");
  const [showClonePicker, setShowClonePicker] = useState(false);
  const [cloneName, setCloneName] = useState("");
  const [cloneUser, setCloneUser] = useState("");
  const [cloneToken, setCloneToken] = useState("");
  const [errMsg, setErrMsg] = useState("");

  useEffect(() => {
    if (!open) return;
    setTab(isLocalDirectMode() ? "browse" : "clone");
    setBrowseDir(""); setTypedPath(""); setWsName(""); setRepoUrl("");
    setCloneParent(""); setCloneBrowseDir(""); setShowClonePicker(false);
    setCloneName(""); setCloneUser(""); setCloneToken(""); setErrMsg("");
  }, [open]);

  const { data: hostRoot } = useQuery({
    queryKey: ["browse-host", ""],
    queryFn: () => ariaApi.browseHost(""),
    enabled: open,
  });

  const registerMut = useMutation({
    mutationFn: ({ name, path }: { name: string; path: string }) => ariaApi.registerWorkspace(name, path),
    onSuccess: (ws) => {
      onWorkspaceReady(ws);
      onClose();
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const cloneMut = useMutation({
    mutationFn: (overrideUrl?: string) =>
      ariaApi.cloneWorkspace(
        (overrideUrl ?? repoUrl).trim(),
        cloneParent.trim() || hostRoot?.home || ".",
        cloneName.trim(),
        cloneUser.trim(),
        cloneToken.trim()
      ),
    onSuccess: (ws) => {
      onWorkspaceReady(ws);
      onClose();
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const pickMut = useMutation({
    mutationFn: () => ariaApi.pickNativeFolder(),
    onSuccess: (res) => {
      if (!res.supported) {
        setErrMsg(res.detail || "Native folder dialog is only available in This Computer mode.");
        return;
      }
      if (!res.cancelled && res.path) {
        setBrowseDir(res.path);
        setTypedPath(res.path);
        setErrMsg("");
      }
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const handleQuickCloneRepo = (repo: GitHubRepoItem) => {
    setRepoUrl(repo.clone_url);
    setCloneName(repo.name);
    cloneMut.mutate(repo.clone_url);
  };

  if (!open) return null;

  const targetPath = typedPath.trim() || browseDir || hostRoot?.current || "";
  const defaultName =
    wsName.trim() || targetPath.split(/[\\/]/).filter(Boolean).at(-1) || "Project";

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl bg-[#09090b] border border-zinc-800 rounded-xl shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
        <div className="px-4 py-3 border-b border-zinc-800 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-white">
            Add Workspace
          </span>
          <button onClick={onClose} className="text-zinc-500 hover:text-white cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-4 pt-2 border-b border-zinc-800 flex gap-2">
          <button
            onClick={() => { setTab("browse"); setErrMsg(""); }}
            className={cn(
              "px-3 py-1.5 text-xs rounded-t-md border-b-2 cursor-pointer",
              tab === "browse" ? "border-white text-white font-semibold" : "border-transparent text-zinc-500"
            )}
          >
            Open Local Folder
          </button>
          <button
            onClick={() => { setTab("clone"); setErrMsg(""); }}
            className={cn(
              "px-3 py-1.5 text-xs rounded-t-md border-b-2 cursor-pointer",
              tab === "clone" ? "border-white text-white font-semibold" : "border-transparent text-zinc-500"
            )}
          >
            Clone Repository
          </button>
        </div>

        {errMsg && (
          <div className="mx-4 mt-3 p-2 rounded bg-rose-950/60 border border-rose-800 text-xs text-rose-200">
            {errMsg}
          </div>
        )}

        {tab === "browse" ? (
          <div className="p-4 flex-1 flex flex-col gap-3 overflow-hidden">
            {isLocalDirectMode() && (
              <button
                type="button"
                disabled={pickMut.isPending}
                onClick={() => pickMut.mutate()}
                className="w-full py-2 px-3 rounded-lg border border-emerald-700/70 bg-emerald-950/35 hover:bg-emerald-950/60 text-emerald-200 text-xs font-semibold inline-flex items-center justify-center gap-2 cursor-pointer"
              >
                <FolderOpen className="w-4 h-4 text-emerald-400" />
                {pickMut.isPending ? "Opening OS Folder Dialog..." : "Choose Native Folder (Finder / Explorer)..."}
              </button>
            )}
            <HostDirectoryPicker
              browseDir={browseDir}
              typedPath={typedPath}
              onTypedPathChange={setTypedPath}
              onBrowseDirChange={setBrowseDir}
            />
            <div className="flex items-center gap-2 pt-1">
              <input
                value={wsName}
                onChange={(e) => setWsName(e.target.value)}
                placeholder={`Label (default: ${defaultName})`}
                className="w-48 bg-black border border-zinc-800 rounded px-2.5 py-1.5 text-xs"
              />
              <button
                onClick={() => registerMut.mutate({ name: defaultName, path: targetPath })}
                disabled={!targetPath || registerMut.isPending}
                className="flex-1 py-1.5 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 disabled:opacity-40 flex items-center justify-center gap-1.5 cursor-pointer"
              >
                <Check className="w-3.5 h-3.5" />
                {registerMut.isPending ? "Opening..." : `Open "${defaultName}"`}
              </button>
            </div>
          </div>
        ) : (
          <div className="p-4 space-y-2.5 text-xs overflow-y-auto">
            <GitHubRepoPicker onSelectRepo={handleQuickCloneRepo} isCloning={cloneMut.isPending} />
            <input
              placeholder="HTTPS Repo URL (https://github.com/org/repo.git)"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              className="w-full bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
            />
            <div className="flex items-center gap-1.5">
              <input
                placeholder={`Target parent folder (default: ${hostRoot?.home ?? "~"})`}
                value={cloneParent}
                onChange={(e) => setCloneParent(e.target.value)}
                className="flex-1 bg-black border border-zinc-800 rounded px-3 py-2 font-mono"
              />
              <button
                type="button"
                onClick={() => setShowClonePicker((p) => !p)}
                className="px-2.5 py-2 rounded bg-zinc-900 border border-zinc-800 text-zinc-300 hover:text-white flex items-center gap-1 cursor-pointer"
              >
                <FolderOpen className="w-3.5 h-3.5" /> Browse
              </button>
            </div>

            {showClonePicker && (
              <HostDirectoryPicker
                browseDir={cloneBrowseDir}
                typedPath={cloneParent}
                onTypedPathChange={setCloneParent}
                onBrowseDirChange={setCloneBrowseDir}
                listMaxHeightClass="max-h-40"
              />
            )}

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
              onClick={() => cloneMut.mutate(undefined)}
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
