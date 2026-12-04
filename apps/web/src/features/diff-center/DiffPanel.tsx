"use client";

import Editor, { DiffEditor } from "@monaco-editor/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Code2, FileDiff, GitPullRequest, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";

function detectLang(path: string): string {
  if (path.endsWith(".py")) return "python";
  if (path.endsWith(".ts") || path.endsWith(".tsx")) return "typescript";
  if (path.endsWith(".js") || path.endsWith(".jsx")) return "javascript";
  if (path.endsWith(".kt") || path.endsWith(".kts")) return "kotlin";
  if (path.endsWith(".json")) return "json";
  if (path.endsWith(".md")) return "markdown";
  return "plaintext";
}

export function DiffPanel() {
  const qc = useQueryClient();
  const { activeWorkspaceId, activeConversationId, activeFilePath, codeViewMode, setCodeViewMode } =
    useControlStore();
  const [selectedDiffFile, setSelectedDiffFile] = useState<string | undefined>(undefined);
  const [editorText, setEditorText] = useState("");
  const [dirty, setDirty] = useState(false);
  const [commitMsg, setCommitMsg] = useState("feat: merge A.R.I.A. conversation worktree");

  const { data: fileData } = useQuery({
    queryKey: ["workspace-file", activeWorkspaceId, activeConversationId, activeFilePath],
    queryFn: () => ariaApi.readFile(activeWorkspaceId, activeFilePath!, activeConversationId),
    enabled: Boolean(activeWorkspaceId && activeFilePath && codeViewMode === "editor"),
  });

  useEffect(() => {
    if (fileData) {
      setEditorText(fileData.content);
      setDirty(false);
    }
  }, [fileData]);

  const saveMut = useMutation({
    mutationFn: () => ariaApi.writeFile(activeWorkspaceId, activeFilePath!, editorText, activeConversationId),
    onSuccess: () => {
      setDirty(false);
      qc.invalidateQueries({ queryKey: ["diffs"] });
    },
  });

  const { data: diffData, isLoading } = useQuery({
    queryKey: ["diffs", activeConversationId, activeWorkspaceId, selectedDiffFile],
    queryFn: () =>
      activeConversationId
        ? ariaApi.getConversationDiffs(activeConversationId, selectedDiffFile)
        : ariaApi.getWorkspaceDiffs(activeWorkspaceId, selectedDiffFile),
    enabled: Boolean((activeConversationId || activeWorkspaceId) && codeViewMode === "diff"),
  });

  const mergeMut = useMutation({
    mutationFn: () => ariaApi.mergeConversation(activeConversationId!, commitMsg),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["diffs"] });
      qc.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
      alert(res.merged ? "Worktree merged cleanly." : res.note || res.error || "Nothing to merge.");
    },
  });

  const discardMut = useMutation({
    mutationFn: () => ariaApi.discardConversation(activeConversationId!),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["diffs"] });
      qc.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
    },
  });

  const prMut = useMutation({
    mutationFn: () => ariaApi.createGitHubPR(activeConversationId!, commitMsg),
    onSuccess: (res) => alert(`PR created: ${res.pr_url}`),
    onError: (err) => alert(err instanceof Error ? err.message : "Failed to create PR"),
  });

  const files = diffData?.files ?? [];
  const activeDiff = diffData?.active_diff ?? null;

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-4 py-2 border-b border-zinc-800/80 bg-[#08080a] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs">
          <button
            onClick={() => setCodeViewMode("editor")}
            className={cn(
              "px-2.5 py-1 rounded flex items-center gap-1.5 cursor-pointer",
              codeViewMode === "editor" ? "bg-zinc-800 text-white font-semibold" : "text-zinc-400"
            )}
          >
            <Code2 className="w-3.5 h-3.5" />
            <span>{activeFilePath ? activeFilePath.split("/").pop() : "Editor"}</span>
            {dirty && <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />}
          </button>
          <button
            onClick={() => setCodeViewMode("diff")}
            className={cn(
              "px-2.5 py-1 rounded flex items-center gap-1.5 cursor-pointer",
              codeViewMode === "diff" ? "bg-zinc-800 text-white font-semibold" : "text-zinc-400"
            )}
          >
            <FileDiff className="w-3.5 h-3.5" />
            <span>Git Diff ({files.length})</span>
          </button>
        </div>

        {codeViewMode === "editor" && activeFilePath && (
          <button
            onClick={() => saveMut.mutate()}
            disabled={!dirty || saveMut.isPending}
            className="px-3 py-1 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 disabled:opacity-40 flex items-center gap-1 cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" /> {saveMut.isPending ? "Saving..." : "Save"}
          </button>
        )}

        {codeViewMode === "diff" && activeConversationId && (
          <div className="flex items-center gap-2">
            <input
              value={commitMsg}
              onChange={(e) => setCommitMsg(e.target.value)}
              className="bg-zinc-950 border border-zinc-800 rounded px-2 py-1 text-xs font-mono w-60"
            />
            <button
              onClick={() => mergeMut.mutate()}
              disabled={mergeMut.isPending}
              className="px-2.5 py-1 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 flex items-center gap-1 cursor-pointer"
            >
              <Check className="w-3.5 h-3.5" /> Merge
            </button>
            <button
              onClick={() => prMut.mutate()}
              disabled={prMut.isPending}
              className="px-2.5 py-1 rounded bg-emerald-600 text-black text-xs font-semibold hover:bg-emerald-500 flex items-center gap-1 cursor-pointer"
            >
              <GitPullRequest className="w-3.5 h-3.5" /> {prMut.isPending ? "PR..." : "Create PR"}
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

      {codeViewMode === "editor" ? (
        <div className="flex-1 bg-black">
          <Editor
            height="100%"
            theme="vs-dark"
            language={activeFilePath ? detectLang(activeFilePath) : "plaintext"}
            value={activeFilePath ? editorText : "// Select any file from Explorer on the left to inspect or edit"}
            onChange={(val) => {
              setEditorText(val ?? "");
              setDirty(true);
            }}
            options={{ readOnly: !activeFilePath, minimap: { enabled: false }, fontSize: 12 }}
          />
        </div>
      ) : (
        <div className="flex-1 flex overflow-hidden">
          <div className="w-60 border-r border-zinc-800/80 bg-[#070709] overflow-y-auto p-1.5 space-y-0.5 font-mono text-[11px]">
            {!files.length && (
              <div className="p-2 text-zinc-500 font-sans">
                {isLoading ? "Loading diff..." : "Working tree clean"}
              </div>
            )}
            {files.map((f) => {
              const isCurrent = (activeDiff?.file_path ?? selectedDiffFile) === f.path;
              return (
                <button
                  key={f.path}
                  onClick={() => setSelectedDiffFile(f.path)}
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
              language={activeDiff ? detectLang(activeDiff.file_path) : "plaintext"}
              original={activeDiff?.original ?? ""}
              modified={activeDiff?.modified ?? "# Select a changed file to inspect side-by-side diff"}
              options={{ readOnly: true, renderSideBySide: true, minimap: { enabled: false }, fontSize: 12 }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
