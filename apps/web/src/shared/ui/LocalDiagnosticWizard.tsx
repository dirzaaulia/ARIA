"use client";

import { Copy, Download, Laptop, Loader2, RefreshCw, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ariaApi, getApiToken, isLocalDirectMode, setApiBaseUrl, setApiToken } from "@/shared/api/client";
import type { SystemDiagnosis } from "@/shared/api/types";
import { DiagChecklist } from "./DiagChecklist";
import { setPreferRemoteHost } from "./useAutoLocalDiagnosis";
import { WirelessPhoneWizard } from "./WirelessPhoneWizard";

const LOCAL_URL = "http://127.0.0.1:8765";

function detectClientOs(): "macOS" | "Windows" | "Linux" {
  if (typeof navigator === "undefined") return "macOS";
  const ua = navigator.userAgent.toLowerCase();
  if (ua.includes("win")) return "Windows";
  if (ua.includes("mac")) return "macOS";
  return "Linux";
}

export function LocalDiagnosticWizard({
  open,
  onClose,
  onConnected,
}: {
  open: boolean;
  onClose: () => void;
  onConnected: () => void;
}) {
  const [osName, setOsName] = useState<"macOS" | "Windows" | "Linux">("macOS");
  const [probeState, setProbeState] = useState<"checking" | "online" | "offline">("checking");
  const [healthInfo, setHealthInfo] = useState<{ os?: string; work_privacy_mode?: boolean } | null>(null);
  const [diag, setDiag] = useState<SystemDiagnosis | null>(null);
  const [needsToken, setNeedsToken] = useState(false);
  const [tokenInput, setTokenInput] = useState("");
  const [copiedCmd, setCopiedCmd] = useState("");
  const [errMsg, setErrMsg] = useState("");

  useEffect(() => {
    setOsName(detectClientOs());
  }, []);

  const fetchDiagnosis = useCallback(async () => {
    try {
      const res = await ariaApi.diagnoseSystem();
      setDiag(res);
      setNeedsToken(false);
      setErrMsg("");
    } catch (e) {
      const msg = e instanceof Error ? e.message : "";
      if (msg.toLowerCase().includes("authentication") || msg.toLowerCase().includes("401")) {
        setNeedsToken(true);
      } else {
        setErrMsg(msg || "Could not run system diagnosis.");
      }
    }
  }, []);

  const probeLocal = useCallback(async () => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1800);
    try {
      const res = await fetch(`${LOCAL_URL}/health`, { signal: ctrl.signal });
      if (!res.ok) throw new Error("Offline");
      const data = (await res.json()) as { os?: string; work_privacy_mode?: boolean };
      setHealthInfo(data);
      setProbeState("online");
      if (isLocalDirectMode()) {
        await fetchDiagnosis();
      }
    } catch {
      setProbeState("offline");
      setHealthInfo(null);
      setDiag(null);
    } finally {
      clearTimeout(timer);
    }
  }, [fetchDiagnosis]);

  useEffect(() => {
    if (!open) return;
    void probeLocal();
    const iv = setInterval(() => {
      void probeLocal();
    }, 2500);
    return () => clearInterval(iv);
  }, [open, probeLocal]);

  if (!open) return null;

  const installCmd =
    osName === "Windows"
      ? "irm https://aria.dirzaaulia.com/install.ps1 | iex"
      : "curl -fsSL https://aria.dirzaaulia.com/install.sh | bash";
  const downloadHref =
    osName === "Windows" ? "/ARIA-Setup-Windows.cmd" : osName === "macOS" ? "/ARIA-Setup-macOS.command" : "";

  const connectAndDiagnose = async () => {
    setPreferRemoteHost(false);
    setApiBaseUrl(LOCAL_URL);
    if (tokenInput.trim()) setApiToken(tokenInput.trim());
    onConnected();
    await fetchDiagnosis();
  };

  const copyText = (txt: string) => {
    void navigator.clipboard?.writeText(txt);
    setCopiedCmd(txt);
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-xl rounded-xl border border-zinc-800 bg-[#0b0b0e] shadow-2xl p-5 space-y-4 text-xs">
        <div className="flex items-center justify-between border-b border-zinc-800/80 pb-3">
          <div className="flex items-center gap-2 font-semibold text-zinc-100">
            <Laptop className="w-4 h-4 text-emerald-400" />
            <span>Automated Local Setup &amp; Diagnosis ({osName})</span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void probeLocal()}
              title="Re-check 127.0.0.1:8765"
              className="p-1.5 rounded hover:bg-zinc-800 text-zinc-400 hover:text-white cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              aria-label="Close diagnosis wizard"
              onClick={onClose}
              className="p-1.5 rounded hover:bg-zinc-800 text-zinc-400 hover:text-white cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {probeState !== "online" ? (
          <div className="space-y-3">
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-amber-950/30 border border-amber-900/50 text-amber-200 font-mono text-[11px]">
              <Loader2 className="w-3.5 h-3.5 animate-spin flex-shrink-0" />
              <span>Waiting for local runner on 127.0.0.1:8765 (auto-checking every 2.5s)...</span>
            </div>
            <p className="text-zinc-300 leading-relaxed">
              Run this <strong>1-time setup</strong> on your {osName} machine — it installs <code>aria</code>,
              enables auto-start, starts Embedded SQLite + Work Privacy Mode, and connects this tab automatically:
            </p>
            <div className="flex items-center gap-2 bg-black border border-emerald-800/60 rounded-lg px-3 py-2.5 font-mono text-[11px] text-emerald-300">
              <span className="truncate flex-1">{installCmd}</span>
              <button
                type="button"
                onClick={() => copyText(installCmd)}
                className="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-black font-semibold inline-flex items-center gap-1 cursor-pointer flex-shrink-0"
              >
                <Copy className="w-3 h-3" /> {copiedCmd === installCmd ? "Copied" : "Copy"}
              </button>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              {downloadHref ? (
                <a
                  href={downloadHref}
                  download
                  className="px-3 py-1.5 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-700 text-zinc-200 font-mono text-[11px] inline-flex items-center gap-1.5"
                >
                  <Download className="w-3.5 h-3.5 text-sky-400" />
                  Download 1-Click Installer ({osName})
                </a>
              ) : (
                <span />
              )}
              <button
                type="button"
                onClick={() => {
                  setPreferRemoteHost(true);
                  onClose();
                }}
                className="px-2.5 py-1.5 rounded text-[11px] font-mono text-zinc-400 hover:text-zinc-200 hover:bg-zinc-900 cursor-pointer"
              >
                Stay on Remote Server
              </button>
            </div>
            {osName === "macOS" && (
              <div className="text-[10px] font-mono text-zinc-500">
                macOS tip: If downloaded, right-click the .command file -&gt; Open on first run (or use Copy above).
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-emerald-950/35 border border-emerald-800/60 text-emerald-200 font-mono text-[11px]">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                Local Runner Online ({healthInfo?.os ?? osName} ·{" "}
                {healthInfo?.work_privacy_mode ? "WORK SAFE" : "PERSONAL"})
              </span>
              {diag && <span className="font-semibold text-emerald-300">Readiness: {diag.ready_score}%</span>}
            </div>

            {(!isLocalDirectMode() || needsToken) && (
              <div className="p-3 rounded-lg bg-black border border-zinc-800 space-y-2">
                {needsToken && (
                  <div className="space-y-1">
                    <div className="text-[11px] text-zinc-300 font-mono">
                      Paste <code>ARIA_API_TOKEN</code> from <code>~/.aria/local.env</code>:
                    </div>
                    <input
                      type="password"
                      value={tokenInput || getApiToken()}
                      onChange={(e) => setTokenInput(e.target.value)}
                      placeholder="Paste local token..."
                      className="w-full px-2.5 py-1.5 rounded bg-zinc-950 border border-zinc-800 font-mono text-zinc-100"
                    />
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => void connectAndDiagnose()}
                  className="w-full py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 text-black font-semibold font-mono cursor-pointer"
                >
                  Connect This Machine &amp; Run Full Diagnosis
                </button>
              </div>
            )}

            {errMsg && <div className="text-[11px] font-mono text-rose-300">{errMsg}</div>}
            {diag && <DiagChecklist diag={diag} onCopy={copyText} />}
            <WirelessPhoneWizard />

            <div className="flex justify-end pt-1">
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1.5 rounded bg-white text-black font-semibold hover:bg-zinc-200 cursor-pointer"
              >
                Start Coding on This Machine
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
