"use client";

import { ArrowUp, AudioLines, Loader2, Mic, MicOff, Minimize2, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef } from "react";
import type { EnginePreference, ExecutionMode } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { SlashCommandMenu, type SlashCommandItem } from "./SlashCommandMenu";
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

const MODE_LABELS: Array<{ value: ExecutionMode; label: string }> = [
  { value: "auto", label: "Auto" },
  { value: "direct", label: "Direct" },
  { value: "team", label: "Team" },
  { value: "mission", label: "Mission" },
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
        <SlashCommandMenu query={prompt} onSelect={handleSlashSelect} />
        <textarea
          ref={taRef}
          rows={1}
          value={prompt}
          onChange={(e) => onPromptChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (prompt.trim() && !isSending) onSubmit();
            }
          }}
          placeholder="Ask A.R.I.A. anything, or instruct an edit..."
          className="w-full bg-transparent text-[13px] text-zinc-100 placeholder-zinc-600 focus:outline-none resize-none leading-relaxed max-h-36"
        />

        <div className="flex items-center justify-between gap-2 pt-1.5 mt-1 border-t border-zinc-800/50">
          <div className="flex items-center gap-1 flex-wrap">
            <select
              value={mode}
              onChange={(e) => onModeChange(e.target.value as ExecutionMode)}
              title="Execution strategy"
              className="bg-zinc-900/90 border border-zinc-800 rounded-md px-2 py-1 text-[11px] font-mono text-zinc-300 hover:text-white focus:outline-none cursor-pointer"
            >
              {MODE_LABELS.map((m) => (
                <option key={m.value} value={m.value}>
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
                autoSpeak ? "text-emerald-400 bg-emerald-950/40" : "text-zinc-500 hover:text-zinc-200"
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
