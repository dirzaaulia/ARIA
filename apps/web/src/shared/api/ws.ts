import { getApiBaseUrl, getApiToken, isLocalDirectMode, req } from "./http";
import type { MissionEvent } from "./types";

export function resolveWsUrl(): string {
  const localBase = getApiBaseUrl();
  if (localBase) {
    return `${localBase.replace(/^http/, "ws")}/api/ws/events`;
  }
  const explicit = process.env.NEXT_PUBLIC_WS_URL;
  if (explicit) return explicit;
  if (typeof window === "undefined") return "";
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  if (window.location.port === "3000") {
    return `${proto}//${window.location.hostname}:8765/api/ws/events`;
  }
  return `${proto}//${window.location.host}/api/ws/events`;
}

export function createEventSocket(
  onEvent: (ev: MissionEvent) => void,
  onStatus?: (status: "connecting" | "connected" | "reconnecting") => void
): () => void {
  if (typeof window === "undefined") return () => {};
  const baseUrl = resolveWsUrl();
  let closed = false;
  let attempt = 0;
  let ws: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const connect = async () => {
    if (closed) return;
    onStatus?.(attempt === 0 ? "connecting" : "reconnecting");
    let wsUrl = baseUrl;
    if (getApiToken() || isLocalDirectMode()) {
      try {
        const { ticket } = await req<{ ticket: string; expires_in: number }>("/api/auth/ws-ticket", {
          method: "POST",
        });
        wsUrl = `${baseUrl}?ticket=${encodeURIComponent(ticket)}`;
      } catch {
        onStatus?.("reconnecting");
        const delay = Math.min(1000 * 2 ** attempt, 15000);
        attempt += 1;
        timer = setTimeout(() => void connect(), delay);
        return;
      }
    }
    if (closed) return;
    ws = new WebSocket(wsUrl);
    ws.onopen = () => {
      attempt = 0;
      onStatus?.("connected");
    };
    ws.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(String(msg.data)) as MissionEvent);
      } catch {}
    };
    ws.onclose = () => {
      if (closed) return;
      onStatus?.("reconnecting");
      const delay = Math.min(1000 * 2 ** attempt, 15000);
      attempt += 1;
      timer = setTimeout(() => void connect(), delay);
    };
  };
  void connect();
  return () => {
    closed = true;
    if (timer) clearTimeout(timer);
    ws?.close();
  };
}
