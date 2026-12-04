"use client";

import { Fingerprint, Globe, KeyRound, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ariaApi, getApiToken, isLocalDirectMode, setApiBaseUrl, setApiToken } from "@/shared/api/client";
import { isWebAuthnSupported, type PasskeyItem } from "@/shared/api/webauthn";
import { PasskeyManagerSection } from "./PasskeyManagerSection";
import { setPreferRemoteHost } from "./useAutoLocalDiagnosis";

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export function TokenPromptModal({ open, onClose, onSaved }: Props) {
  const [token, setToken] = useState(() => getApiToken());
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [passkeyEnabled, setPasskeyEnabled] = useState(false);
  const [passkeys, setPasskeys] = useState<PasskeyItem[]>([]);

  const refreshStatus = useCallback(async () => {
    try {
      const st = await ariaApi.authStatus();
      setAuthenticated(st.authenticated);
      setPasskeyEnabled(st.passkey_enabled);
      if (st.authenticated) {
        const list = await ariaApi.listPasskeys().catch(() => []);
        setPasskeys(list);
      } else {
        setPasskeys([]);
      }
    } catch {
      setAuthenticated(false);
      setPasskeyEnabled(false);
    }
  }, []);

  useEffect(() => {
    if (open) void refreshStatus();
  }, [open, refreshStatus]);

  if (!open) return null;

  const handlePasskeyLogin = async () => {
    setErr("");
    setBusy(true);
    try {
      await ariaApi.loginWithPasskey();
      setApiToken("");
      onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Passkey sign-in failed");
    } finally {
      setBusy(false);
    }
  };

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
            <span>Sign in to A.R.I.A.</span>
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
          {isLocalDirectMode()
            ? "Connected to This Computer (127.0.0.1:8765). Sign in with your local token or switch back to Cloud."
            : "Owner-only access. Sign in with your Passkey (FaceID / TouchID / Windows Hello) or token (30-day session)."}
        </p>

        {isLocalDirectMode() && (
          <button
            type="button"
            onClick={() => {
              setPreferRemoteHost(true);
              setApiBaseUrl("");
              onSaved();
              onClose();
            }}
            className="w-full py-2 px-3 rounded-md bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 cursor-pointer"
          >
            <Globe className="w-4 h-4" />
            Switch to Cloud (Auto Sign-In)
          </button>
        )}

        {passkeyEnabled && isWebAuthnSupported() && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void handlePasskeyLogin()}
            className="w-full py-2 px-3 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
          >
            <Fingerprint className="w-4 h-4" />
            {busy ? "Verifying Passkey..." : "Sign in with Passkey"}
          </button>
        )}

        <input
          type="password"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          placeholder="Paste ARIA_API_TOKEN..."
          className="w-full px-3 py-2 rounded-md bg-black border border-zinc-800 text-xs font-mono text-zinc-100 focus:outline-none focus:border-zinc-600"
        />

        {authenticated && (
          <PasskeyManagerSection
            passkeys={passkeys}
            onChanged={() => void refreshStatus()}
            onError={setErr}
          />
        )}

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
