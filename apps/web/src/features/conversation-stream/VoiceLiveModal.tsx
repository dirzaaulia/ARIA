"use client";

import { Mic, MicOff, VolumeX, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/shared/lib/utils";
import { useVoiceSpeech } from "./useVoiceSpeech";

interface VoiceLiveModalProps {
  open: boolean;
  onClose: () => void;
  onSendVoicePrompt: (text: string) => void;
  isProcessing: boolean;
  latestAssistantReply: string;
}

export function VoiceLiveModal({
  open,
  onClose,
  onSendVoicePrompt,
  isProcessing,
  latestAssistantReply,
}: VoiceLiveModalProps) {
  const [lang, setLang] = useState<"id-ID" | "en-US">("id-ID");
  const [transcript, setTranscript] = useState("");
  const lastSpokenRef = useRef(latestAssistantReply);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const voice = useVoiceSpeech({
    lang,
    continuous: false,
    onInterimTranscript: (txt) => setTranscript(txt),
    onFinalTranscript: (txt) => {
      if (!txt) return;
      setTranscript(txt);
      onSendVoicePrompt(txt);
    },
  });

  useEffect(() => {
    if (!open) {
      voice.stopListening();
      voice.stopSpeaking();
      lastSpokenRef.current = latestAssistantReply;
      return;
    }
    lastSpokenRef.current = latestAssistantReply;
    if (voice.supported) voice.startListening();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (open && !isProcessing && latestAssistantReply && latestAssistantReply !== lastSpokenRef.current) {
      lastSpokenRef.current = latestAssistantReply;
      void voice.speakText(latestAssistantReply);
    }
  }, [open, isProcessing, latestAssistantReply, voice]);

  useEffect(() => {
    if (!open) return;
    let frame = 0;
    let phase = 0;
    const draw = () => {
      const cv = canvasRef.current;
      const ctx = cv?.getContext("2d");
      if (cv && ctx) {
        const w = cv.width;
        const h = cv.height;
        ctx.clearRect(0, 0, w, h);
        phase += voice.speaking ? 0.14 : voice.listening ? 0.08 : 0.03;
        const base = 36 + (voice.speaking ? Math.sin(phase * 2) * 8 : voice.listening ? Math.sin(phase) * 4 : 0);
        const grad = ctx.createRadialGradient(w / 2, h / 2, 6, w / 2, h / 2, base * 1.45);
        const color = voice.speaking ? "52,211,153" : voice.listening ? "56,189,248" : "161,161,170";
        grad.addColorStop(0, `rgba(${color}, 0.9)`);
        grad.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(w / 2, h / 2, base * 1.45, 0, Math.PI * 2);
        ctx.fill();
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [open, voice.listening, voice.speaking]);

  if (!open) return null;

  const statusText = voice.speaking
    ? "Speaking ($0 Edge-TTS) · Tap orb to interrupt"
    : isProcessing
      ? "A.R.I.A. is thinking..."
      : voice.listening
        ? "Listening · Speak naturally..."
        : "Paused · Tap mic to speak";

  return (
    <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-md flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-zinc-800 bg-[#09090b] p-5 flex flex-col items-center gap-4 shadow-2xl">
        <div className="w-full flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-200">Voice Mode · $0</span>
            <button
              type="button"
              onClick={() => setLang((l) => (l === "id-ID" ? "en-US" : "id-ID"))}
              className="px-2 py-0.5 rounded bg-zinc-900 border border-zinc-800 text-[10px] font-mono text-zinc-300 cursor-pointer"
            >
              {lang}
            </button>
          </div>
          <button type="button" onClick={onClose} className="text-zinc-500 hover:text-white cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            if (voice.speaking) voice.stopSpeaking();
            else if (voice.listening) voice.stopListening();
            else voice.startListening();
          }}
          className="cursor-pointer rounded-full focus:outline-none"
        >
          <canvas ref={canvasRef} width={160} height={160} className="w-40 h-40" />
        </button>

        <p className="text-xs font-mono text-zinc-400 text-center">{statusText}</p>
        {transcript && (
          <div className="w-full p-2.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs text-zinc-200 text-center">
            “{transcript}”
          </div>
        )}
        {voice.voiceError && <p className="text-[11px] text-rose-400">{voice.voiceError}</p>}

        <div className="flex items-center gap-3 pt-1">
          <button
            type="button"
            onClick={() => (voice.listening ? voice.stopListening() : voice.startListening())}
            className={cn(
              "px-4 py-2 rounded-full text-xs font-semibold flex items-center gap-1.5 cursor-pointer",
              voice.listening ? "bg-sky-500 text-black" : "bg-zinc-900 border border-zinc-700 text-zinc-200"
            )}
          >
            {voice.listening ? <Mic className="w-3.5 h-3.5" /> : <MicOff className="w-3.5 h-3.5" />}
            {voice.listening ? "Listening" : "Speak"}
          </button>
          {voice.speaking && (
            <button
              type="button"
              onClick={voice.stopSpeaking}
              className="px-3 py-2 rounded-full bg-zinc-900 border border-zinc-700 text-xs text-zinc-200 flex items-center gap-1 cursor-pointer"
            >
              <VolumeX className="w-3.5 h-3.5" /> Stop Audio
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
