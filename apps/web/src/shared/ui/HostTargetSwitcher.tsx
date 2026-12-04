"use client";

import { Activity, ChevronDown, Globe, Laptop, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { getApiBaseUrl, isLocalDirectMode, setApiBaseUrl } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";
import { setPreferRemoteHost } from "./useAutoLocalDiagnosis";

const LOCAL_URL = "http://127.0.0.1:8765";

export function HostTargetSwitcher({
  hostEpoch,
  onHostChanged,
  onOpenWizard,
}: {
  hostEpoch: number;
  onHostChanged: () => void;
  onOpenWizard: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [localActive, setLocalActive] = useState(false);
  const [localDetected, setLocalDetected] = useState(false);
  const [activeBase, setActiveBase] = useState("");
  const [probing, setProbing] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const isLocal = isLocalDirectMode();
    setLocalActive(isLocal);
    setActiveBase(getApiBaseUrl());
    if (isLocal) {
      setLocalDetected(true);
      return;
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1500);
    void fetch(`${LOCAL_URL}/health`, { signal: ctrl.signal })
      .then((r) => setLocalDetected(r.ok))
      .catch(() => setLocalDetected(false))
      .finally(() => clearTimeout(timer));
  }, [hostEpoch, open]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const connectLocal = async () => {
    setProbing(true);
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 2000);
    try {
      const res = await fetch(`${LOCAL_URL}/health`, { signal: ctrl.signal });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setPreferRemoteHost(false);
      setApiBaseUrl(LOCAL_URL);
      setLocalActive(true);
      setActiveBase(LOCAL_URL);
      setOpen(false);
      onHostChanged();
    } catch {
      setOpen(false);
      onOpenWizard();
    } finally {
      clearTimeout(timer);
      setProbing(false);
    }
  };

  const switchRemote = () => {
    setPreferRemoteHost(true);
    setApiBaseUrl("");
    setLocalActive(false);
    setActiveBase("");
    setOpen(false);
    onHostChanged();
  };

  return (
    <div ref={boxRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title={
          localActive
            ? `Direct Local Mode: ${activeBase} · 0 bytes sent to remote server`
            : "Switch between Cloud 24/7 and This Machine (127.0.0.1:8765)"
        }
        className={cn(
          "px-2 py-1 rounded-md border text-[11px] font-mono inline-flex items-center gap-1.5 transition cursor-pointer",
          localActive
            ? "border-emerald-700/80 bg-emerald-950/40 text-emerald-200 hover:border-emerald-500"
            : "border-zinc-800 bg-zinc-900/80 text-zinc-300 hover:border-zinc-600"
        )}
      >
        {localActive ? (
          <Laptop className="w-3 h-3 text-emerald-400" />
        ) : (
          <Globe className="w-3 h-3 text-zinc-400" />
        )}
        <span>{localActive ? "This Computer" : "Cloud 24/7"}</span>
        {!localActive && localDetected && (
          <span
            title="This computer is also ready for local private work"
            className="w-1.5 h-1.5 rounded-full bg-emerald-400"
          />
        )}
        <ChevronDown className="w-3 h-3 text-zinc-400" />
      </button>

      {open && (
        <div className="absolute left-0 mt-1.5 w-80 rounded-lg border border-zinc-800 bg-[#0b0b0e] shadow-2xl z-50 p-2.5 space-y-2 text-xs">
          <div className="flex items-start gap-2 text-[10px] font-mono text-emerald-200/90 bg-emerald-950/30 border border-emerald-900/50 rounded p-2">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0 mt-0.5" />
            <span>
              Cloud 24/7 runs on your server and signs in automatically. Use &quot;This Computer&quot; only
              for private office repos on this laptop or Mac.
            </span>
          </div>

          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <button
              type="button"
              disabled={probing}
              onClick={() => void connectLocal()}
              className="flex-1 px-2.5 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-black font-semibold inline-flex items-center justify-center gap-1 cursor-pointer"
            >
              <Laptop className="w-3.5 h-3.5" />
              {probing ? "Connecting..." : "Use This Computer"}
            </button>
            {localActive && (
              <button
                type="button"
                onClick={switchRemote}
                className="px-2.5 py-1.5 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-700 text-zinc-200 cursor-pointer"
              >
                Use Cloud (24/7)
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onOpenWizard();
            }}
            className="w-full px-2.5 py-1.5 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-[11px] font-mono text-sky-300 inline-flex items-center justify-center gap-1.5 cursor-pointer"
          >
            <Activity className="w-3.5 h-3.5" /> Check Computer Setup
          </button>
        </div>
      )}
    </div>
  );
}
