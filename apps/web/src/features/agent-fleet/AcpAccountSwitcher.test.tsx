import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ariaApi } from "@/shared/api/client";
import type { AcpProfileItem } from "@/shared/api/types";
import { AcpAccountSwitcher } from "./AcpAccountSwitcher";

const PROFILES: AcpProfileItem[] = [
  {
    id: "pro-1",
    label: "Pro Main",
    tier: "pro",
    app_data_dir: "antigravity-pro-1",
    priority: 90,
    enabled: true,
    status: "active",
    requests_count: 34,
    consecutive_failures: 0,
    cooldown_until: null,
    last_used_at: null,
    last_error: null,
    login_command: "agy acp --app-data-dir=antigravity-pro-1 --login",
    quota_health: "low",
    soft_quota_limit: 40,
    usage_ratio: 0.85,
    quota_warning: "Usage 34/40 — quota may be getting low",
  },
  {
    id: "pro-2",
    label: "Pro Backup",
    tier: "pro",
    app_data_dir: "antigravity-pro-2",
    priority: 90,
    enabled: false,
    status: "active",
    requests_count: 0,
    consecutive_failures: 0,
    cooldown_until: null,
    last_used_at: null,
    last_error: null,
    login_command: "agy acp --app-data-dir=antigravity-pro-2 --login",
    quota_health: "healthy",
    soft_quota_limit: 40,
    usage_ratio: 0,
    quota_warning: null,
  },
];

describe("AcpAccountSwitcher", () => {
  beforeEach(() => {
    vi.spyOn(ariaApi, "listAcpProfiles").mockResolvedValue(PROFILES);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders active quota pill and switches to standby account on click", async () => {
    const activateSpy = vi
      .spyOn(ariaApi, "activateAcpProfile")
      .mockResolvedValue({ ...PROFILES[1]!, enabled: true });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AcpAccountSwitcher />
      </QueryClientProvider>
    );

    expect(await screen.findByText("Pro Main")).toBeTruthy();
    expect(screen.getByText("34/40")).toBeTruthy();

    fireEvent.click(screen.getByTitle(/Active Antigravity Account/i));
    expect(await screen.findByText("Pro Backup")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Switch" }));
    await waitFor(() => {
      expect(activateSpy).toHaveBeenCalledWith("pro-2");
    });
  });
});
