"use client";

import { useEffect, useRef } from "react";
import { getApiToken, isLocalDirectMode, setApiBaseUrl } from "@/shared/api/client";
import type { SystemDiagnosis } from "@/shared/api/types";

export const PREFER_REMOTE_KEY = "aria_prefer_remote";
const LOCAL_URL = "http://127.0.0.1:8765";

export function isPreferRemoteHost(): boolean {
  if (typeof window === "undefined") return false;
  return window.localStorage.getItem(PREFER_REMOTE_KEY) === "1";
}

export function setPreferRemoteHost(prefer: boolean): void {
  if (typeof window === "undefined") return;
  if (prefer) {
    window.localStorage.setItem(PREFER_REMOTE_KEY, "1");
  } else {
    window.localStorage.removeItem(PREFER_REMOTE_KEY);
  }
}

export function useAutoLocalDiagnosis({
  onOpenWizard,
  onConnected,
  hostnameOverride,
}: {
  onOpenWizard: () => void;
  onConnected: () => void;
  hostnameOverride?: string;
}) {
  const ranRef = useRef(false);
  const openRef = useRef(onOpenWizard);
  const connRef = useRef(onConnected);
  useEffect(() => {
    openRef.current = onOpenWizard;
    connRef.current = onConnected;
  });

  useEffect(() => {
    if (ranRef.current || typeof window === "undefined") return;
    ranRef.current = true;

    const params = new URLSearchParams(window.location.search);
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    if (params.has("local") || params.has("magic") || hashParams.has("local")) return;
    if (/android|iphone|ipad|ipod|mobile/i.test(navigator.userAgent)) return;
    if (isPreferRemoteHost()) return;

    const host = (hostnameOverride ?? window.location.hostname).toLowerCase();
    const isRemoteOrigin = host !== "127.0.0.1" && host !== "localhost";

    if (isRemoteOrigin) {
      // Heal stale 127.0.0.1:8765 left by earlier auto-switch when no local token is present.
      if (isLocalDirectMode() && !getApiToken()) {
        setApiBaseUrl("");
        connRef.current();
      }
      return;
    }

    const run = async () => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 1500);
      try {
        const res = await fetch(`${LOCAL_URL}/health`, { signal: ctrl.signal });
        clearTimeout(timer);
        if (!res.ok) throw new Error("offline");

        const tok = getApiToken();
        const diagUrl = isLocalDirectMode() ? `${LOCAL_URL}/api/system/diagnose` : "/api/system/diagnose";
        const diagRes = await fetch(diagUrl, {
          credentials: isLocalDirectMode() ? "omit" : "include",
          headers: tok ? { Authorization: `Bearer ${tok}` } : {},
        });
        if (!diagRes.ok) {
          openRef.current();
          return;
        }
        const diag = (await diagRes.json()) as SystemDiagnosis;
        if (diag.ready_score < 100) {
          openRef.current();
        }
      } catch {
        clearTimeout(timer);
        if (isRemoteOrigin && !isLocalDirectMode()) {
          openRef.current();
        }
      }
    };

    void run();
  }, [hostnameOverride]);
}
