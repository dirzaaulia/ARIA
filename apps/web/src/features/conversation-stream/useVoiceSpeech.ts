"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ariaApi } from "@/shared/api/client";

interface SpeechRecAlternative {
  transcript: string;
}
interface SpeechRecResult {
  isFinal: boolean;
  0: SpeechRecAlternative;
}
interface SpeechRecEvent {
  resultIndex: number;
  results: ArrayLike<SpeechRecResult>;
}
interface SpeechRecInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: SpeechRecEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}
type SpeechRecCtor = new () => SpeechRecInstance;

function getSpeechCtor(): SpeechRecCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecCtor;
    webkitSpeechRecognition?: SpeechRecCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function useVoiceSpeech(opts?: {
  lang?: "id-ID" | "en-US";
  continuous?: boolean;
  onFinalTranscript?: (text: string) => void;
  onInterimTranscript?: (text: string) => void;
}) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const recRef = useRef<SpeechRecInstance | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const urlRef = useRef<string | null>(null);
  const shouldKeepListening = useRef(false);

  const onFinalRef = useRef(opts?.onFinalTranscript);
  const onInterimRef = useRef(opts?.onInterimTranscript);
  useEffect(() => {
    onFinalRef.current = opts?.onFinalTranscript;
    onInterimRef.current = opts?.onInterimTranscript;
  });

  useEffect(() => {
    setSupported(Boolean(getSpeechCtor()));
    return () => {
      shouldKeepListening.current = false;
      try {
        recRef.current?.stop();
      } catch {}
      audioRef.current?.pause();
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    };
  }, []);

  const stopListening = useCallback(() => {
    shouldKeepListening.current = false;
    setListening(false);
    try {
      recRef.current?.stop();
    } catch {}
  }, []);

  const stopSpeaking = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current);
      urlRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  const startListening = useCallback(() => {
    const Ctor = getSpeechCtor();
    if (!Ctor) {
      setVoiceError("Browser Web Speech API tidak tersedia (gunakan Chrome/Edge).");
      return;
    }
    setVoiceError("");
    stopSpeaking();
    try {
      recRef.current?.stop();
    } catch {}
    const rec = new Ctor();
    rec.lang = opts?.lang ?? "id-ID";
    rec.interimResults = true;
    rec.continuous = Boolean(opts?.continuous);
    rec.onresult = (ev) => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const res = ev.results[i];
        const t = res?.[0]?.transcript ?? "";
        if (res?.isFinal) {
          onFinalRef.current?.(t.trim());
        } else {
          interim += t;
        }
      }
      onInterimRef.current?.(interim.trim());
    };
    rec.onerror = (ev) => {
      if (ev.error !== "no-speech" && ev.error !== "aborted") {
        setVoiceError(`Mic error: ${ev.error}`);
      }
    };
    rec.onend = () => {
      if (shouldKeepListening.current) {
        try {
          rec.start();
        } catch {
          setListening(false);
        }
      } else {
        setListening(false);
      }
    };
    recRef.current = rec;
    shouldKeepListening.current = Boolean(opts?.continuous);
    setListening(true);
    rec.start();
  }, [opts?.continuous, opts?.lang, stopSpeaking]);

  const speakText = useCallback(
    async (text: string, voice = "en-US-AvaMultilingualNeural") => {
      if (!text.trim()) return;
      stopSpeaking();
      setVoiceError("");
      setSpeaking(true);
      try {
        const blob = await ariaApi.synthesizeVoice(text, voice);
        const url = URL.createObjectURL(blob);
        urlRef.current = url;
        const audio = new Audio(url);
        audioRef.current = audio;
        audio.onended = () => setSpeaking(false);
        audio.onerror = () => setSpeaking(false);
        await audio.play();
      } catch (e) {
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          const clean = text.replace(/```[\s\S]*?```/g, " code omitted ").replace(/[`*_#>~|]+/g, " ").trim().slice(0, 1200);
          if (clean) {
            const utt = new SpeechSynthesisUtterance(clean);
            utt.onend = () => setSpeaking(false);
            utt.onerror = () => setSpeaking(false);
            window.speechSynthesis.speak(utt);
            return;
          }
        }
        setSpeaking(false);
        setVoiceError(e instanceof Error ? e.message : "Voice synthesis failed");
      }
    },
    [stopSpeaking]
  );

  return { supported, listening, speaking, voiceError, startListening, stopListening, speakText, stopSpeaking };
}
