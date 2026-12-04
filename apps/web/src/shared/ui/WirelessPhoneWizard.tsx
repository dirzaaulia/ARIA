"use client";

import { Smartphone, Wifi } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { AndroidDeviceItem } from "@/shared/api/opsTypes";

export function WirelessPhoneWizard() {
  const [devices, setDevices] = useState<AndroidDeviceItem[]>([]);
  const [adbAvailable, setAdbAvailable] = useState(false);
  const [pairHost, setPairHost] = useState("");
  const [pairCode, setPairCode] = useState("");
  const [connHost, setConnHost] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const refreshDevices = useCallback(async () => {
    try {
      const res = await ariaApi.listAndroidDevices();
      setAdbAvailable(res.adb_available);
      setDevices(res.devices);
    } catch {
      setAdbAvailable(false);
    }
  }, []);

  useEffect(() => {
    void refreshDevices();
  }, [refreshDevices]);

  if (!adbAvailable) return null;

  const handlePairAndConnect = async () => {
    setMsg("");
    setBusy(true);
    try {
      if (pairHost.trim() && pairCode.trim()) {
        await ariaApi.pairWirelessDevice(pairHost.trim(), pairCode.trim());
      }
      if (connHost.trim()) {
        await ariaApi.connectWirelessDevice(connHost.trim());
      }
      setMsg("Phone connected wirelessly via Wi-Fi / Tailscale!");
      await refreshDevices();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Wireless ADB setup failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-950 p-3 space-y-2 text-[11px]">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-zinc-200 inline-flex items-center gap-1.5">
          <Smartphone className="w-3.5 h-3.5 text-emerald-400" />
          Wireless Phone Testing (No USB Cable)
        </span>
        <button
          type="button"
          onClick={() => void refreshDevices()}
          className="text-[10px] font-mono text-sky-400 hover:underline cursor-pointer"
        >
          Refresh ({devices.length})
        </button>
      </div>

      {devices.length > 0 && (
        <div className="space-y-1">
          {devices.map((d) => (
            <div key={d.id} className="px-2 py-1 rounded bg-black border border-zinc-900 font-mono text-[10px] flex justify-between">
              <span className="text-emerald-300">{d.id}</span>
              <span className="text-zinc-400">{d.transport} · {d.state}</span>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-1.5 font-mono">
        <input
          value={pairHost}
          onChange={(e) => setPairHost(e.target.value)}
          placeholder="Pair IP:Port (optional)"
          className="px-2 py-1 rounded bg-black border border-zinc-800 text-zinc-100"
        />
        <input
          value={pairCode}
          onChange={(e) => setPairCode(e.target.value)}
          placeholder="6-digit pairing code"
          className="px-2 py-1 rounded bg-black border border-zinc-800 text-zinc-100"
        />
        <input
          value={connHost}
          onChange={(e) => setConnHost(e.target.value)}
          placeholder="Connect IP:Port (e.g. :5555)"
          className="px-2 py-1 rounded bg-black border border-zinc-800 text-zinc-100"
        />
      </div>

      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] text-zinc-400 truncate">{msg || "Enable Wireless Debugging on Android 11+"}</span>
        <button
          type="button"
          disabled={busy || (!connHost.trim() && !pairHost.trim())}
          onClick={() => void handlePairAndConnect()}
          className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-black font-semibold inline-flex items-center gap-1 cursor-pointer flex-shrink-0"
        >
          <Wifi className="w-3 h-3" /> {busy ? "Connecting..." : "Connect Phone"}
        </button>
      </div>
    </div>
  );
}
