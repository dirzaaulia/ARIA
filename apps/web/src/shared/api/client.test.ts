import { afterEach, describe, expect, it, vi } from "vitest";
import { ariaApi, getApiToken, registerAuthHandler, resolveWsUrl } from "./client";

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
        headers: expect.objectContaining({
          Authorization: "Bearer tok-abc",
          "Content-Type": "application/json",
        }),
      })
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
