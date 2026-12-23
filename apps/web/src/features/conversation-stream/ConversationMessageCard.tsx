"use client";

import { AlertTriangle, CheckCircle2, Volume2, VolumeX } from "lucide-react";
import type { ConversationMessage } from "@/shared/api/types";
import { cn } from "@/shared/lib/utils";
import { CollapsibleResponseBody } from "./CollapsibleResponseBody";
import { MessageCopyButton } from "./MessageCopyButton";
import { TurnProcessAccordion } from "./TurnProcessAccordion";

interface ConversationMessageCardProps {
  message: ConversationMessage;
  isSpeaking: boolean;
  onToggleSpeak: (text: string) => void;
}

export function ConversationMessageCard({
  message: m,
  isSpeaking,
  onToggleSpeak,
}: ConversationMessageCardProps) {
  const isAssistant = m.role === "assistant";
  const qualitySummary =
    typeof m.metadata?.quality_summary === "string" ? m.metadata.quality_summary : "";
  const qualityFailed = m.metadata?.quality_passed === false;
  const modelUsed = typeof m.metadata?.model_used === "string" ? m.metadata.model_used : "";
  const durationMs = typeof m.metadata?.duration_ms === "number" ? m.metadata.duration_ms : 0;
  const durationLabel =
    durationMs >= 1000 ? `${(durationMs / 1000).toFixed(1)}s` : durationMs > 0 ? `${durationMs}ms` : "";
  const formattedTime = new Date(m.created_at).toLocaleTimeString("en-GB", { hour12: false });

  return (
    <div
      className={cn(
        "group rounded-xl border px-3.5 py-2.5",
        m.role === "user"
          ? "bg-zinc-900/70 border-zinc-800 ml-10 text-white"
          : "bg-[#08080b] border-zinc-800/80 text-zinc-200"
      )}
    >
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <div className="flex items-center gap-2 text-[10px] font-mono text-zinc-400 min-w-0">
          <span className="uppercase font-semibold text-zinc-400">{m.role}</span>
          <span>{formattedTime}</span>
          {isAssistant && (modelUsed || durationLabel) && (
            <span className="px-1.5 py-0.5 rounded bg-zinc-900 border border-zinc-800 text-teal-300/90 truncate">
              {[modelUsed, durationLabel].filter(Boolean).join(" · ")}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1">
          {isAssistant && (
            <button
              type="button"
              onClick={() => onToggleSpeak(m.content)}
              title="Speak response ($0 Edge-TTS)"
              className="p-1 rounded text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 cursor-pointer"
            >
              {isSpeaking ? <VolumeX className="w-3 h-3" /> : <Volume2 className="w-3 h-3" />}
            </button>
          )}
          <MessageCopyButton text={m.content} />
        </div>
      </div>

      {isAssistant && (
        <TurnProcessAccordion missionId={m.mission_id} conversationId={m.conversation_id} isRunning={false} />
      )}

      {isAssistant ? (
        <CollapsibleResponseBody content={m.content} />
      ) : (
        <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed">{m.content}</div>
      )}

      {isAssistant && qualitySummary && (
        <div
          className={cn(
            "mt-2.5 pt-2 border-t border-zinc-800/70 flex items-center gap-1.5 text-[11px] font-mono",
            qualityFailed ? "text-rose-400" : "text-emerald-400"
          )}
        >
          {qualityFailed ? (
            <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0" />
          ) : (
            <CheckCircle2 className="w-3.5 h-3.5 flex-shrink-0" />
          )}
          <span>{qualitySummary}</span>
        </div>
      )}
    </div>
  );
}
