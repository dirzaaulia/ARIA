"use client";

import { AlertTriangle, CheckCircle2, Copy, Info, XCircle } from "lucide-react";
import type { SystemDiagCheck, SystemDiagnosis } from "@/shared/api/types";

function StatusIcon({ status }: { status: SystemDiagCheck["status"] }) {
  if (status === "ok") return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />;
  if (status === "warn") return <AlertTriangle className="w-3.5 h-3.5 text-amber-400 flex-shrink-0" />;
  if (status === "fail") return <XCircle className="w-3.5 h-3.5 text-rose-400 flex-shrink-0" />;
  return <Info className="w-3.5 h-3.5 text-sky-400 flex-shrink-0" />;
}

export function DiagChecklist({
  diag,
  onCopy,
}: {
  diag: SystemDiagnosis;
  onCopy: (txt: string) => void;
}) {
  return (
    <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
      <div className="flex items-center justify-between text-[11px] font-mono text-zinc-400">
        <span>{diag.summary}</span>
        <span className={diag.service_installed ? "text-emerald-400" : "text-zinc-500"}>
          Auto-Start: {diag.service_installed ? "ON" : "OFF"}
        </span>
      </div>
      {diag.checks.map((chk) => (
        <div
          key={chk.id}
          className="p-2 rounded bg-black border border-zinc-900 flex items-start justify-between gap-2"
        >
          <div className="flex items-start gap-2 min-w-0">
            <StatusIcon status={chk.status} />
            <div className="min-w-0">
              <div className="font-mono font-semibold text-zinc-200">{chk.label}</div>
              <div className="text-[10px] font-mono text-zinc-500 truncate">{chk.detail}</div>
            </div>
          </div>
          {chk.fix_cmd && (
            <button
              type="button"
              onClick={() => onCopy(chk.fix_cmd!)}
              title={chk.fix_cmd}
              className="px-2 py-0.5 rounded bg-zinc-900 hover:bg-zinc-800 text-[10px] font-mono text-sky-300 inline-flex items-center gap-1 flex-shrink-0 cursor-pointer"
            >
              <Copy className="w-2.5 h-2.5" /> Fix
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
