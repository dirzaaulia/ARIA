let authHandler: (() => void) | null = null;
const BASE_STORAGE_KEY = "aria_api_base";

export function registerAuthHandler(fn: () => void): void {
  authHandler = fn;
}

/**
 * Rebuilds a local runner base URL from constants and a numeric port, so text
 * read from the URL hash or localStorage never reaches fetch/WebSocket/img as-is.
 * Returns "" for anything other than http://127.0.0.1[:port] or http://localhost[:port].
 */
export function canonicalLocalBase(raw: string): string {
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed) return "";
  let u: URL;
  try {
    u = new URL(trimmed);
  } catch {
    return "";
  }
  if (u.protocol !== "http:" || u.pathname !== "/" || u.search || u.hash || u.username || u.password) return "";
  const host = u.hostname === "127.0.0.1" ? "127.0.0.1" : u.hostname === "localhost" ? "localhost" : "";
  if (!host) return "";
  if (u.port === "") return `http://${host}`;
  const port = Number.parseInt(u.port, 10);
  return port >= 1 && port <= 65535 ? `http://${host}:${port}` : "";
}

export function isAllowedLocalBase(raw: string): boolean {
  return !raw.trim() || canonicalLocalBase(raw) !== "";
}

export function getApiBaseUrl(): string {
  if (typeof window === "undefined") return "";
  const base = canonicalLocalBase(window.localStorage.getItem(BASE_STORAGE_KEY) ?? "");
  if (!base) return "";
  const host = window.location.hostname.toLowerCase();
  const isRemote = Boolean(host) && host !== "127.0.0.1" && host !== "localhost";
  const hasLocalToken = Boolean(window.localStorage.getItem("aria_api_token"));
  if (isRemote && !hasLocalToken) {
    window.localStorage.removeItem(BASE_STORAGE_KEY);
    return "";
  }
  return base;
}

export function setApiBaseUrl(base: string): void {
  if (typeof window === "undefined") return;
  const normalized = base.trim().replace(/\/+$/, "");
  if (!normalized) {
    window.localStorage.removeItem(BASE_STORAGE_KEY);
    return;
  }
  const canonical = canonicalLocalBase(normalized);
  if (!canonical) {
    throw new Error("Local backend URL must be http://127.0.0.1:<port> or http://localhost:<port>");
  }
  window.localStorage.setItem(BASE_STORAGE_KEY, canonical);
}

export function isLocalDirectMode(): boolean {
  return Boolean(getApiBaseUrl());
}

export function resolveApiUrl(path: string): string {
  const base = getApiBaseUrl();
  return base ? `${base}${path}` : path;
}

export function getApiToken(): string {
  if (typeof window !== "undefined") {
    const stored = window.localStorage.getItem("aria_api_token");
    if (stored) return stored;
  }
  return process.env.NEXT_PUBLIC_ARIA_TOKEN ?? "";
}

export function setApiToken(token: string): void {
  if (typeof window === "undefined") return;
  const trimmed = token.trim();
  if (trimmed) {
    window.localStorage.setItem("aria_api_token", trimmed);
  } else {
    window.localStorage.removeItem("aria_api_token");
  }
}

export async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getApiToken();
  const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const res = await fetch(resolveApiUrl(path), {
    credentials: isLocalDirectMode() ? "omit" : "include",
    ...init,
    headers: { "Content-Type": "application/json", ...authHeaders, ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    if (res.status === 401 && authHandler) {
      authHandler();
    }
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}
