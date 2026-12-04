"use client";

import { Fingerprint, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import { isWebAuthnSupported, type PasskeyItem } from "@/shared/api/webauthn";

export function PasskeyManagerSection({
  passkeys,
  onChanged,
  onError,
}: {
  passkeys: PasskeyItem[];
  onChanged: () => void;
  onError: (msg: string) => void;
}) {
  const [label, setLabel] = useState("My Laptop / Phone");
  const [busy, setBusy] = useState(false);

  if (!isWebAuthnSupported()) return null;

  const handleRegister = async () => {
    setErrorSafe("");
    setBusy(true);
    try {
      await ariaApi.registerPasskey(label);
      onChanged();
    } catch (e) {
      setErrorSafe(e instanceof Error ? e.message : "Passkey registration failed");
    } finally {
      setBusy(false);
    }
  };

  function setErrorSafe(msg: string) {
    onError(msg);
  }

  const handleDelete = async (id: string) => {
    setBusy(true);
    try {
      await ariaApi.deletePasskey(id);
      onChanged();
    } catch (e) {
      setErrorSafe(e instanceof Error ? e.message : "Failed to remove passkey");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pt-3 border-t border-zinc-800/80 space-y-2.5">
      <div className="flex items-center justify-between text-[11px] font-mono text-emerald-300">
        <span className="inline-flex items-center gap-1.5">
          <Fingerprint className="w-3.5 h-3.5" /> Owner Passkeys (Biometric)
        </span>
        <span className="text-zinc-500">{passkeys.length} registered</span>
      </div>

      {passkeys.length > 0 && (
        <div className="space-y-1 max-h-28 overflow-y-auto">
          {passkeys.map((pk) => (
            <div
              key={pk.id}
              className="flex items-center justify-between px-2 py-1 rounded bg-black border border-zinc-800 text-[11px] font-mono"
            >
              <span className="text-zinc-200 truncate">{pk.label}</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleDelete(pk.id)}
                title="Revoke passkey"
                className="text-zinc-500 hover:text-rose-400 cursor-pointer disabled:opacity-50"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="flex gap-1.5">
        <input
          type="text"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder="Device label (e.g. MacBook / Pixel)"
          className="flex-1 px-2.5 py-1 rounded bg-black border border-zinc-800 text-[11px] font-mono text-zinc-200 focus:outline-none focus:border-zinc-600"
        />
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleRegister()}
          className="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white text-[11px] font-mono font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
        >
          <Plus className="w-3 h-3" /> {busy ? "Wait..." : "Add Passkey"}
        </button>
      </div>
    </div>
  );
}
