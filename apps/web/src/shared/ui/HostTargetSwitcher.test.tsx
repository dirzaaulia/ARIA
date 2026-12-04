import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl } from "@/shared/api/client";
import { HostTargetSwitcher } from "./HostTargetSwitcher";

describe("HostTargetSwitcher", () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("probes 127.0.0.1:8765 and switches to This Computer when reachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    const onHostChanged = vi.fn();

    render(
      <HostTargetSwitcher hostEpoch={0} onHostChanged={onHostChanged} onOpenWizard={vi.fn()} />
    );
    expect(screen.getByText("Cloud 24/7")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Cloud 24\/7/i }));
    expect(await screen.findByText(/Check Computer Setup/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Use This Computer/i }));
    await waitFor(() => {
      expect(getApiBaseUrl()).toBe("http://127.0.0.1:8765");
      expect(onHostChanged).toHaveBeenCalledTimes(1);
    });
  });
});
