"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderGit2, Lock, Search } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { GitHubRepoItem } from "@/shared/api/opsTypes";

interface GitHubRepoPickerProps {
  onSelectRepo: (repo: GitHubRepoItem) => void;
  isCloning: boolean;
}

export function GitHubRepoPicker({ onSelectRepo, isCloning }: GitHubRepoPickerProps) {
  const qc = useQueryClient();
  const [pat, setPat] = useState("");
  const [filter, setFilter] = useState("");
  const [authErr, setAuthErr] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["github-repos"],
    queryFn: ariaApi.listGitHubRepos,
    staleTime: 30000,
  });

  const saveMut = useMutation({
    mutationFn: () => ariaApi.saveGitHubToken(pat.trim()),
    onSuccess: () => {
      setPat("");
      setAuthErr("");
      void qc.invalidateQueries({ queryKey: ["github-repos"] });
    },
    onError: (err) => setAuthErr(err instanceof Error ? err.message : "Invalid GitHub token"),
  });

  if (isLoading) {
    return <div className="text-[11px] font-mono text-zinc-400">Checking GitHub connection...</div>;
  }

  if (!data?.connected) {
    return (
      <div className="p-2.5 rounded-lg border border-zinc-800 bg-zinc-950 space-y-2 text-xs">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-zinc-200">
          <FolderGit2 className="w-3.5 h-3.5 text-emerald-400" />
          <span>Connect GitHub Account ($0 PAT — Access Private &amp; Public Repos)</span>
        </div>
        <div className="flex gap-1.5">
          <input
            type="password"
            value={pat}
            onChange={(e) => setPat(e.target.value)}
            placeholder="Paste GitHub Personal Access Token (ghp_ / github_pat_...)"
            className="flex-1 bg-black border border-zinc-800 rounded px-2.5 py-1.5 font-mono text-[11px] text-zinc-100"
          />
          <button
            type="button"
            disabled={!pat.trim() || saveMut.isPending}
            onClick={() => saveMut.mutate()}
            className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-black text-[11px] font-semibold cursor-pointer"
          >
            {saveMut.isPending ? "Saving..." : "Connect"}
          </button>
        </div>
        {authErr && <div className="text-[10px] font-mono text-rose-400">{authErr}</div>}
      </div>
    );
  }

  const shown = data.repos.filter((r) =>
    r.full_name.toLowerCase().includes(filter.trim().toLowerCase())
  );

  return (
    <div className="p-2.5 rounded-lg border border-zinc-800 bg-zinc-950 space-y-2">
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <span className="font-mono text-emerald-300 inline-flex items-center gap-1.5">
          <FolderGit2 className="w-3.5 h-3.5" /> @{data.username} ({data.repos.length} repos)
        </span>
        <div className="relative flex-1 max-w-52">
          <Search className="w-3 h-3 text-zinc-400 absolute left-2 top-2" />
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter repositories..."
            className="w-full bg-black border border-zinc-800 rounded pl-6 pr-2 py-1 text-[11px] font-mono text-zinc-200"
          />
        </div>
      </div>

      <div className="max-h-36 overflow-y-auto divide-y divide-zinc-900 rounded border border-zinc-900 bg-black">
        {shown.slice(0, 25).map((repo) => (
          <button
            key={repo.id}
            type="button"
            disabled={isCloning}
            onClick={() => onSelectRepo(repo)}
            className="w-full px-2.5 py-1.5 text-left hover:bg-zinc-900 flex items-center justify-between gap-2 text-[11px] font-mono cursor-pointer disabled:opacity-40"
          >
            <span className="text-zinc-200 truncate inline-flex items-center gap-1.5">
              {repo.private && <Lock className="w-3 h-3 text-amber-400 flex-shrink-0" />}
              {repo.full_name}
            </span>
            <span className="text-[10px] text-emerald-400 flex-shrink-0">1-Click Clone</span>
          </button>
        ))}
      </div>
    </div>
  );
}
