"use client";

import { KeyRound, X } from "lucide-react";
import { useState } from "react";
import { ariaApi, getApiToken, isLocalDirectMode, setApiToken } from "@/shared/api/client";

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export function TokenPromptModal({ open, onClose, onSaved }: Props) {
  const [token, setToken] = useState(() => getApiToken());
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  if (!open) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      await ariaApi.loginWithSession({ token });
      setApiToken(isLocalDirectMode() ? token : "");
      onSaved();
      onClose();
    } catch {
      // Fallback for test/proxy setups without /api/auth/session
      setApiToken(token);
      onSaved();
      onClose();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
      <form
        onSubmit={handleSave}
        className="w-full max-w-md rounded-xl border border-zinc-800 bg-zinc-950 p-5 space-y-4 shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-200">
            <KeyRound className="w-4 h-4 text-amber-400" />
            <span>API Access Token</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close token modal"
            className="text-zinc-500 hover:text-zinc-200 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-zinc-400">
          Required when connecting remotely (e.g. Tailscale Serve) or when <code>ARIA_API_TOKEN</code> is enabled.
        </p>

        <input
          type="password"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          placeholder="Paste ARIA_API_TOKEN..."
          className="w-full px-3 py-2 rounded-md bg-black border border-zinc-800 text-xs font-mono text-zinc-100 focus:outline-none focus:border-zinc-600"
        />

        <div className="flex items-center justify-between pt-1">
          <button
            type="button"
            onClick={() => {
              setToken("");
              setApiToken("");
              onSaved();
              onClose();
            }}
            className="text-xs text-zinc-500 hover:text-rose-400 cursor-pointer"
          >
            Clear Token
          </button>
          <div className="flex gap-2">
            {err && <span className="text-[11px] text-rose-400 self-center">{err}</span>}
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-md bg-zinc-900 text-xs text-zinc-300 hover:bg-zinc-800 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="px-3 py-1.5 rounded-md bg-emerald-600 text-xs font-medium text-white hover:bg-emerald-500 cursor-pointer disabled:opacity-50"
            >
              {busy ? "Signing in..." : "Save & Reconnect"}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
