import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ariaApi } from "@/shared/api/client";
import type { AcpProfileItem } from "@/shared/api/types";
import { AcpProfilePoolSection } from "./AcpProfilePoolSection";

const SAMPLE_PROFILES: AcpProfileItem[] = [
  {
    id: "pro-1",
    label: "Pro Account 1",
    tier: "pro",
    app_data_dir: "antigravity-pro-1",
    priority: 80,
    enabled: true,
    status: "cooldown",
    requests_count: 32,
    consecutive_failures: 1,
    cooldown_until: "2026-11-30T16:00:00Z",
    last_used_at: null,
    last_error: "429 rate limit",
    login_command: "agy acp --app-data-dir=antigravity-pro-1 --login",
    quota_health: "low",
    soft_quota_limit: 40,
    usage_ratio: 0.8,
    quota_warning: "Usage 32/40 — quota may be getting low",
  },
  {
    id: "plus-1",
    label: "Plus Account 1",
    tier: "plus",
    app_data_dir: "antigravity-plus-1",
    priority: 50,
    enabled: false,
    status: "active",
    requests_count: 3,
    consecutive_failures: 0,
    cooldown_until: null,
    last_used_at: null,
    last_error: null,
    login_command: "agy acp --app-data-dir=antigravity-plus-1 --login",
    quota_health: "healthy",
    soft_quota_limit: 20,
    usage_ratio: 0.15,
    quota_warning: null,
  },
];

function renderPool() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AcpProfilePoolSection />
    </QueryClientProvider>
  );
}

describe("AcpProfilePoolSection", () => {
  beforeEach(() => {
    vi.spyOn(ariaApi, "listAcpProfiles").mockResolvedValue(SAMPLE_PROFILES);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("switches active account, resets usage/health, and adds a new profile", async () => {
    const activateSpy = vi
      .spyOn(ariaApi, "activateAcpProfile")
      .mockResolvedValue({ ...SAMPLE_PROFILES[1]!, enabled: true });
    const resetSpy = vi
      .spyOn(ariaApi, "resetAcpProfile")
      .mockResolvedValue({ ...SAMPLE_PROFILES[0]!, status: "active", requests_count: 0 });
    const upsertSpy = vi.spyOn(ariaApi, "upsertAcpProfile").mockResolvedValue({
      ...SAMPLE_PROFILES[0]!,
      id: "pro-2",
      label: "Pro 2",
      app_data_dir: "antigravity-pro-2",
      login_command: "agy acp --app-data-dir=antigravity-pro-2 --login",
    });

    renderPool();
    expect(await screen.findByText("Pro Account 1")).toBeTruthy();
    expect(screen.getByText("Plus Account 1")).toBeTruthy();
    expect(screen.getByText("QUOTA LOW")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Switch Active/i }));
    await waitFor(() => {
      expect(activateSpy).toHaveBeenCalledWith("plus-1");
    });

    const resetBtns = screen.getAllByRole("button", { name: /Reset/i });
    fireEvent.click(resetBtns[0]!);
    await waitFor(() => {
      expect(resetSpy).toHaveBeenCalledWith("pro-1");
    });

    fireEvent.click(screen.getByRole("button", { name: /Add Pro\/Plus Profile/i }));
    fireEvent.change(screen.getByPlaceholderText(/id \(e\.g\. pro-2\)/i), { target: { value: "pro-2" } });
    fireEvent.change(screen.getByPlaceholderText(/label/i), { target: { value: "Pro 2" } });
    fireEvent.change(screen.getByPlaceholderText(/app-data-dir/i), {
      target: { value: "antigravity-pro-2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(upsertSpy).toHaveBeenCalledWith({
        id: "pro-2",
        label: "Pro 2",
        tier: "pro",
        app_data_dir: "antigravity-pro-2",
      });
    });
  });
});
