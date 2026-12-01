import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl, getApiToken } from "@/shared/api/client";
import ControlCenterPage from "./page";

vi.mock("@/features/workspace-sidebar/WorkspaceSidebar", () => ({
  WorkspaceSidebar: () => <div data-testid="sidebar" />,
}));
vi.mock("@/features/conversation-stream/ConversationPanel", () => ({
  ConversationPanel: () => <div data-testid="conv-panel" />,
}));
vi.mock("@/features/agent-fleet/AcpAccountSwitcher", () => ({
  AcpAccountSwitcher: () => <div data-testid="acp-switch" />,
}));
vi.mock("@/shared/api/ws", () => ({
  createEventSocket: () => () => {},
  resolveWsUrl: () => "ws://127.0.0.1:8765/api/ws/events",
}));

describe("ControlCenterPage hash pairing and strict offline badge", () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
    vi.restoreAllMocks();
  });

  it("pairs #local and #token from URL fragment, scrubs hash, and renders STRICT OFFLINE", async () => {
    window.history.replaceState({}, "", "/#local=http://127.0.0.1:8765&token=hash-tok-99");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: string) => {
        if (input.endsWith("/api/agents/fleet")) {
          return {
            ok: true,
            json: async () => ({
              acp_agents: [],
              llm_providers: [],
              toolchains: { android_cli: { available: false } },
              privacy: {
                work_privacy_mode: true,
                strict_local_only: true,
                allowed_providers: ["ollama"],
                allowed_models: [],
                protected_branches: ["main"],
                local_db_enforced: true,
              },
            }),
          };
        }
        return { ok: true, json: async () => [] };
      })
    );

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ControlCenterPage />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(getApiBaseUrl()).toBe("http://127.0.0.1:8765");
      expect(getApiToken()).toBe("hash-tok-99");
      expect(window.location.hash).toBe("");
    });
    expect(await screen.findByText("STRICT OFFLINE")).toBeTruthy();
  });
});
