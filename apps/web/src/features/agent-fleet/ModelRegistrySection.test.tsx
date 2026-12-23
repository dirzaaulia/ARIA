import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ariaApi } from "@/shared/api/client";
import type { RegisteredModelItem } from "@/shared/api/types";
import { ModelRegistrySection } from "./ModelRegistrySection";

const SAMPLE_MODELS: RegisteredModelItem[] = [
  {
    id: "groq:openai/gpt-oss-120b",
    provider: "Groq Cloud (Free Tier)",
    gateway: "groq",
    model_id: "openai/gpt-oss-120b",
    display_name: "GPT OSS 120B",
    upstream_model: null,
    access_type: "free-tier",
    authentication: "api-key",
    trust_tier: "trusted",
    capabilities: ["coding"],
    context_window: 131072,
    max_output_tokens: null,
    quota: {},
    pricing: { input: 0, output: 0 },
    status: "active",
    health_score: 100,
    benchmark_score: 95,
    category_scores: { coding: 100 },
    priority: 60,
    discovery_source: "groq:catalog",
    last_verified: null,
    consecutive_failures: 0,
    avg_latency_ms: 210,
    cooldown_until: null,
  },
  {
    id: "opencode:big-pickle",
    provider: "OpenCode Zen",
    gateway: "opencode",
    model_id: "big-pickle",
    display_name: "Big Pickle",
    upstream_model: null,
    access_type: "stealth",
    authentication: "api-key",
    trust_tier: "untrusted_stealth",
    capabilities: ["coding", "reasoning"],
    context_window: 200000,
    max_output_tokens: null,
    quota: {},
    pricing: { input: 0, output: 0 },
    status: "discovered",
    health_score: 100,
    benchmark_score: 0,
    category_scores: {},
    priority: 40,
    discovery_source: "opencode:catalog",
    last_verified: null,
    consecutive_failures: 0,
    avg_latency_ms: 0,
    cooldown_until: null,
  },
];

function renderSection() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ModelRegistrySection />
    </QueryClientProvider>
  );
}

describe("ModelRegistrySection", () => {
  beforeEach(() => {
    vi.spyOn(ariaApi, "listModelRegistry").mockResolvedValue(SAMPLE_MODELS);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders trust badges, runs discovery, and triggers model qualification", async () => {
    const discoverSpy = vi
      .spyOn(ariaApi, "discoverModels")
      .mockResolvedValue({ discovered_total: 12, by_gateway: { kilo: 8, opencode: 4 } });
    const qualifySpy = vi
      .spyOn(ariaApi, "qualifyModel")
      .mockResolvedValue({ id: "opencode:big-pickle", status: "active", benchmark_score: 100 });

    renderSection();
    expect(await screen.findByText("TRUSTED")).toBeTruthy();
    expect(screen.getByText("UNTRUSTED_STEALTH")).toBeTruthy();
    expect(screen.getByText(/bench N\/A/)).toBeTruthy();
    expect(screen.getByText(/bench 95%/)).toBeTruthy();
    expect(screen.getByLabelText("Routing Policy")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Qualify Batch/i })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Hunt & Discover Models/i }));
    await waitFor(() => {
      expect(discoverSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Discovered 12 LLM models across 2 gateways/i)).toBeTruthy();
    });

    const qualifyButtons = screen.getAllByRole("button", { name: /^Qualify$/i });
    expect(qualifyButtons).toHaveLength(2);
    fireEvent.click(qualifyButtons[1]!);
    await waitFor(() => {
      expect(qualifySpy).toHaveBeenCalledWith("opencode:big-pickle");
    });
  });
});
