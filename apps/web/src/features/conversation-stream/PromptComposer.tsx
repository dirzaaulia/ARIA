"use client";

import { ArrowUp, AudioLines, Loader2, Mic, MicOff, Minimize2, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { EnginePreference, ExecutionMode } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import {
  getMatchingSlashCommands,
  isBareSlashCommand,
  SlashCommandMenu,
  type SlashCommandItem,
} from "./SlashCommandMenu";
import { useVoiceSpeech } from "./useVoiceSpeech";

interface PromptComposerProps {
  prompt: string;
  onPromptChange: (value: string) => void;
  mode: ExecutionMode;
  onModeChange: (mode: ExecutionMode) => void;
  engine: EnginePreference;
  onEngineChange: (engine: EnginePreference) => void;
  autoSpeak: boolean;
  onToggleAutoSpeak: () => void;
  onOpenVoiceModal: () => void;
  onCompact?: () => void;
  isCompacting?: boolean;
  onSubmit: () => void;
  isSending: boolean;
}

const MODE_LABELS: Array<{ value: ExecutionMode; label: string; tip: string }> = [
  { value: "auto", label: "Auto", tip: "Auto-select Direct, Team, or Mission by task scope" },
  { value: "direct", label: "Direct", tip: "Single agent fast pass (chat or small edit)" },
  { value: "team", label: "Team", tip: "Planner -> Implementer -> Code Reviewer" },
  { value: "mission", label: "Mission", tip: "Full worktree isolation + approval + security/tests" },
  { value: "orchestrator", label: "Orchestrator", tip: "Smartest Planner + fastest Executor ($0)" },
];

const ENGINE_LABELS: Array<{ value: EnginePreference; label: string }> = [
  { value: "auto", label: "Engine: Auto" },
  { value: "native", label: "Native $0" },
  { value: "acp", label: "Antigravity CLI" },
];

export function PromptComposer({
  prompt,
  onPromptChange,
  mode,
  onModeChange,
  engine,
  onEngineChange,
  autoSpeak,
  onToggleAutoSpeak,
  onOpenVoiceModal,
  onCompact,
  isCompacting,
  onSubmit,
  isSending,
}: PromptComposerProps) {
  const taRef = useRef<HTMLTextAreaElement>(null);
  const [slashIndex, setSlashIndex] = useState(0);
  const [slashHint, setSlashHint] = useState<string | null>(null);
  const slashMatches = getMatchingSlashCommands(prompt);
  const activeModeTip = MODE_LABELS.find((m) => m.value === mode)?.tip ?? "";

  const dictVoice = useVoiceSpeech({
    lang: "id-ID",
    continuous: false,
    onFinalTranscript: (txt) => {
      if (!txt) return;
      onPromptChange(prompt ? `${prompt.trimEnd()} ${txt}` : txt);
    },
  });

  useEffect(() => {
    const el = taRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 144)}px`;
  }, [prompt]);

  const handleSlashSelect = (item: SlashCommandItem) => {
    if (item.action === "compact") {
      onPromptChange("");
      onCompact?.();
      return;
    }
    if (item.action === "mode_mission") {
      onModeChange("mission");
    }
    onPromptChange(item.insertText ?? "");
    taRef.current?.focus();
  };

  return (
    <div className="px-4 py-2.5 bg-[#050505]">
      <div className="max-w-3xl mx-auto rounded-xl border border-zinc-800/90 bg-[#0b0b0e] focus-within:border-zinc-600 transition px-3 pt-2.5 pb-2 shadow-lg">
        <SlashCommandMenu query={prompt} selectedIndex={slashIndex} onSelect={handleSlashSelect} />
        {slashHint && (
          <div className="mb-1.5 px-2 py-1 rounded bg-amber-950/60 border border-amber-800/60 text-[11px] font-mono text-amber-200">
            {slashHint}
          </div>
        )}
        <textarea
          ref={taRef}
          rows={1}
          value={prompt}
          onChange={(e) => {
            setSlashIndex(0);
            if (slashHint) setSlashHint(null);
            onPromptChange(e.target.value);
          }}
          onKeyDown={(e) => {
            if (slashMatches.length > 0) {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSlashIndex((i) => (i + 1) % slashMatches.length);
                return;
              }
              if (e.key === "ArrowUp") {
                e.preventDefault();
                setSlashIndex((i) => (i - 1 + slashMatches.length) % slashMatches.length);
                return;
              }
              if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
                e.preventDefault();
                const picked = slashMatches[slashIndex] ?? slashMatches[0];
                if (picked) handleSlashSelect(picked);
                return;
              }
            }
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (isBareSlashCommand(prompt)) {
                setSlashHint("Add your task prompt after the command before sending.");
                return;
              }
              if (prompt.trim() && !isSending) onSubmit();
            }
          }}
          placeholder="Ask A.R.I.A. anything, or type / for commands..."
          className="w-full bg-transparent text-[13px] text-zinc-50 placeholder:text-zinc-500/75 placeholder:italic focus:outline-none resize-none leading-relaxed max-h-36"
        />

        <div className="flex items-center justify-between gap-2 pt-1.5 mt-1 border-t border-zinc-800/50">
          <div className="flex items-center gap-1 flex-wrap">
            <select
              value={mode}
              onChange={(e) => onModeChange(e.target.value as ExecutionMode)}
              title={activeModeTip}
              className="bg-zinc-900/90 border border-zinc-800 rounded-md px-2 py-1 text-[11px] font-mono text-zinc-300 hover:text-white focus:outline-none cursor-pointer"
            >
              {MODE_LABELS.map((m) => (
                <option key={m.value} value={m.value} title={m.tip}>
                  {m.label}
                </option>
              ))}
            </select>

            <select
              value={engine}
              onChange={(e) => onEngineChange(e.target.value as EnginePreference)}
              title="Coding agent engine preference"
              className="bg-zinc-900/90 border border-zinc-800 rounded-md px-2 py-1 text-[11px] font-mono text-emerald-300 hover:text-white focus:outline-none cursor-pointer"
            >
              {ENGINE_LABELS.map((eOpt) => (
                <option key={eOpt.value} value={eOpt.value}>
                  {eOpt.label}
                </option>
              ))}
            </select>

            {onCompact && (
              <button
                type="button"
                disabled={isCompacting}
                onClick={onCompact}
                title="Compact older conversation history into summary"
                className="px-2 py-1 rounded-md text-[11px] font-mono text-zinc-400 hover:text-white hover:bg-zinc-800 disabled:opacity-40 flex items-center gap-1 cursor-pointer"
              >
                <Minimize2 className="w-3 h-3 text-sky-400" />
                <span className="hidden sm:inline">{isCompacting ? "..." : "Compact"}</span>
              </button>
            )}

            <button
              type="button"
              onClick={onToggleAutoSpeak}
              title={autoSpeak ? "Auto-read replies ON ($0 Edge-TTS)" : "Auto-read replies OFF"}
              className={cn(
                "p-1.5 rounded-md transition cursor-pointer",
                autoSpeak ? "text-emerald-400 bg-emerald-950/40" : "text-zinc-400 hover:text-zinc-200"
              )}
            >
              {autoSpeak ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
            </button>
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => (dictVoice.listening ? dictVoice.stopListening() : dictVoice.startListening())}
              title={dictVoice.listening ? "Stop voice dictation" : "Dictate into prompt ($0 STT)"}
              className={cn(
                "p-1.5 rounded-md transition cursor-pointer",
                dictVoice.listening
                  ? "bg-sky-500/20 text-sky-400"
                  : "text-zinc-400 hover:text-white hover:bg-zinc-800"
              )}
            >
              {dictVoice.listening ? <Mic className="w-3.5 h-3.5 animate-pulse" /> : <MicOff className="w-3.5 h-3.5" />}
            </button>

            <button
              type="button"
              onClick={onOpenVoiceModal}
              title="Live Voice Mode ($0)"
              className="px-2 py-1 rounded-md text-[11px] font-mono text-zinc-300 hover:text-white hover:bg-zinc-800 flex items-center gap-1 cursor-pointer"
            >
              <AudioLines className="w-3.5 h-3.5 text-emerald-400" />
              <span className="hidden sm:inline">Voice</span>
            </button>

            <button
              type="button"
              onClick={onSubmit}
              disabled={!prompt.trim() || isSending}
              title="Send (Enter)"
              className="w-7 h-7 rounded-lg bg-white text-black hover:bg-zinc-200 disabled:opacity-30 flex items-center justify-center cursor-pointer transition"
            >
              {isSending ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ArrowUp className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
