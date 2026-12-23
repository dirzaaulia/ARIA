"use client";

import { KeyRound, MoreHorizontal, ShieldCheck, Stethoscope, Wifi } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/shared/lib/utils";

interface HeaderSystemMenuProps {
  wsStatus: string;
  workPrivacy?: {
    work_privacy_mode: boolean;
    strict_local_only?: boolean;
    allowed_providers: string[];
  };
  onOpenDiagnose: () => void;
  onOpenToken: () => void;
}

export function HeaderSystemMenu({
  wsStatus,
  workPrivacy,
  onOpenDiagnose,
  onOpenToken,
}: HeaderSystemMenuProps) {
  const [open, setOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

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

  return (
    <div ref={boxRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="System & Console Menu"
        title="Diagnose, API Token & System Status"
        className={cn(
          "h-7 w-7 rounded-md border flex items-center justify-center transition cursor-pointer",
          open
            ? "border-teal-500/70 bg-teal-950/60 text-teal-200"
            : "border-zinc-800/90 bg-zinc-900/70 text-zinc-400 hover:border-teal-700/70 hover:text-teal-200"
        )}
      >
        <MoreHorizontal className="w-3.5 h-3.5" />
      </button>

      {open && (
        <div className="absolute right-0 mt-1.5 w-60 rounded-lg border border-teal-900/60 bg-[#080d0f] shadow-2xl p-1.5 z-50 space-y-1 text-xs">
          <div className="px-2.5 py-1.5 rounded bg-zinc-950/80 border border-zinc-800/70 flex items-center justify-between text-[10px] font-mono">
            <span className="inline-flex items-center gap-1.5 text-zinc-400">
              <Wifi className="w-3 h-3 text-teal-400" /> WS · $0
            </span>
            <span className={wsStatus === "connected" ? "text-teal-300" : "text-amber-300"}>
              {wsStatus}
            </span>
          </div>

          {workPrivacy?.work_privacy_mode && (
            <div className="px-2.5 py-1.5 rounded bg-teal-950/40 border border-teal-800/50 text-[10px] font-mono text-teal-200 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-teal-400 flex-shrink-0" />
              <span className="truncate">
                {workPrivacy.strict_local_only ? "STRICT OFFLINE" : "WORK SAFE"} ·{" "}
                {workPrivacy.allowed_providers.length} providers
              </span>
            </div>
          )}

          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onOpenDiagnose();
            }}
            className="w-full px-2.5 py-1.5 rounded text-left text-zinc-200 hover:bg-teal-950/50 hover:text-teal-200 flex items-center gap-2 font-mono text-[11px] cursor-pointer"
          >
            <Stethoscope className="w-3.5 h-3.5 text-teal-400" />
            <span>Diagnose Local & Setup</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onOpenToken();
            }}
            className="w-full px-2.5 py-1.5 rounded text-left text-zinc-200 hover:bg-teal-950/50 hover:text-teal-200 flex items-center gap-2 font-mono text-[11px] cursor-pointer"
          >
            <KeyRound className="w-3.5 h-3.5 text-teal-400" />
            <span>Configure API Token</span>
          </button>
        </div>
      )}
    </div>
  );
}
