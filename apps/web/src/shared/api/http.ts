let authHandler: (() => void) | null = null;

export function registerAuthHandler(fn: () => void): void {
  authHandler = fn;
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
  const res = await fetch(path, {
    credentials: "include",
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
