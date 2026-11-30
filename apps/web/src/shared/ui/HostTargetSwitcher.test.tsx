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

  it("probes 127.0.0.1:8765 and switches to This Machine when reachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    const onHostChanged = vi.fn();

    render(
      <HostTargetSwitcher hostEpoch={0} onHostChanged={onHostChanged} onOpenWizard={vi.fn()} />
    );
    expect(screen.getByText("Remote Host")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Remote Host/i }));
    expect(await screen.findByText(/Auto-Diagnosis & Setup Wizard/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Connect This Machine/i }));
    await waitFor(() => {
      expect(getApiBaseUrl()).toBe("http://127.0.0.1:8765");
      expect(onHostChanged).toHaveBeenCalledTimes(1);
    });
  });
});
