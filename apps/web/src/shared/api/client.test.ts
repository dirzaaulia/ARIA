import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ariaApi,
  getApiToken,
  isAllowedLocalBase,
  registerAuthHandler,
  resolveApiUrl,
  resolveWsUrl,
  setApiBaseUrl,
} from "./client";

describe("ariaApi client", () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("reads Bearer token from localStorage and attaches Authorization header", async () => {
    window.localStorage.setItem("aria_api_token", "tok-abc");
    expect(getApiToken()).toBe("tok-abc");

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [],
    });
    vi.stubGlobal("fetch", fetchMock);

    await ariaApi.listWorkspaces();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/workspaces",
      expect.objectContaining({
        credentials: "include",
        headers: expect.objectContaining({
          Authorization: "Bearer tok-abc",
          "Content-Type": "application/json",
        }),
      })
    );
  });

  it("supports Direct Local Mode (127.0.0.1) for REST and WebSocket and rejects non-local hosts", async () => {
    expect(isAllowedLocalBase("http://127.0.0.1:8765")).toBe(true);
    expect(isAllowedLocalBase("https://evil.example.com")).toBe(false);
    expect(() => setApiBaseUrl("https://evil.example.com")).toThrow();

    setApiBaseUrl("http://127.0.0.1:8765/");
    window.localStorage.setItem("aria_api_token", "tok-local");
    expect(resolveApiUrl("/api/workspaces")).toBe("http://127.0.0.1:8765/api/workspaces");
    expect(resolveWsUrl()).toBe("ws://127.0.0.1:8765/api/ws/events");

    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => [] });
    vi.stubGlobal("fetch", fetchMock);
    await ariaApi.listWorkspaces();
    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8765/api/workspaces",
      expect.objectContaining({ credentials: "omit" })
    );
  });

  it("throws descriptive error on non-ok response and triggers auth handler on 401", async () => {
    const onAuth = vi.fn();
    registerAuthHandler(onAuth);
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      text: async () => "Unauthorized",
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(ariaApi.listMissions()).rejects.toThrow("Unauthorized");
    expect(onAuth).toHaveBeenCalledTimes(1);
  });

  it("routes local port 3000 WebSocket requests to backend port 8765", () => {
    const prev = process.env.NEXT_PUBLIC_WS_URL;
    delete process.env.NEXT_PUBLIC_WS_URL;
    const url = resolveWsUrl();
    expect(url).toMatch(/\/api\/ws\/events$/);
    if (prev !== undefined) process.env.NEXT_PUBLIC_WS_URL = prev;
  });

  it("issues short-lived WS ticket via Bearer header instead of URL query token", async () => {
    window.localStorage.setItem("aria_api_token", "tok-secret");
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ ticket: "wst-123", expires_in: 30 }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const out = await ariaApi.issueWsTicket();
    expect(out.ticket).toBe("wst-123");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/ws-ticket",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ Authorization: "Bearer tok-secret" }),
      })
    );
  });
});
