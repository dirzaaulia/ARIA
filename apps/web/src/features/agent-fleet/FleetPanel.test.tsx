import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ariaApi } from "@/shared/api/client";
import { FleetPanel } from "./FleetPanel";

describe("FleetPanel Work Privacy Mode", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders Work Privacy Mode banner and BLOCKED badge on restricted providers", async () => {
    vi.spyOn(ariaApi, "listAcpProfiles").mockResolvedValue([]);
    vi.spyOn(ariaApi, "listModelRegistry").mockResolvedValue([]);
    vi.spyOn(ariaApi, "getFleet").mockResolvedValue({
      acp_agents: [],
      llm_providers: [
        {
          id: "ollama",
          name: "Local Ollama",
          tier: "L",
          model: "qwen2.5-coder:7b",
          configured: true,
          cost: "$0",
          circuit_state: "closed",
          last_error: null,
          privacy_blocked: false,
        },
        {
          id: "gemini-free",
          name: "Google AI Studio (Free Tier)",
          tier: "A",
          model: "gemini-3-flash-preview",
          configured: true,
          cost: "$0",
          circuit_state: "closed",
          last_error: null,
          privacy_blocked: true,
        },
      ],
      mcp_servers: [],
      toolchains: { android_cli: { available: true, binary: "android" } },
      privacy: {
        work_privacy_mode: true,
        allowed_providers: ["groq", "ollama"],
        allowed_models: [],
        protected_branches: ["main", "master"],
        local_db_enforced: true,
      },
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <FleetPanel />
      </QueryClientProvider>
    );

    expect(await screen.findByText(/Work Privacy Mode active/i)).toBeTruthy();
    expect(screen.getByText("BLOCKED (WORK MODE)")).toBeTruthy();
  });
});
