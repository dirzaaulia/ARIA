import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl } from "@/shared/api/client";
import { setPreferRemoteHost, useAutoLocalDiagnosis } from "./useAutoLocalDiagnosis";

function Harness({
  onOpenWizard,
  onConnected,
  host = "aria.dirzaaulia.com",
}: {
  onOpenWizard: () => void;
  onConnected: () => void;
  host?: string;
}) {
  useAutoLocalDiagnosis({ onOpenWizard, onConnected, hostnameOverride: host });
  return null;
}

describe("useAutoLocalDiagnosis", () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("opens wizard automatically on remote desktop when local runner is offline", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    const open = vi.fn();
    render(<Harness onOpenWizard={open} onConnected={vi.fn()} />);

    await waitFor(() => expect(open).toHaveBeenCalledTimes(1));
  });

  it("respects Stay on Remote preference and does not auto-open wizard", async () => {
    setPreferRemoteHost(true);
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const open = vi.fn();

    render(<Harness onOpenWizard={open} onConnected={vi.fn()} />);
    await new Promise((r) => setTimeout(r, 30));
    expect(open).not.toHaveBeenCalled();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("auto-connects silently when runner is healthy (100%) and opens wizard when <100%", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ status: "healthy" }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ ready_score: 100 }) });
    vi.stubGlobal("fetch", fetchMock);
    const open = vi.fn();
    const conn = vi.fn();

    render(<Harness onOpenWizard={open} onConnected={conn} />);
    await waitFor(() => expect(conn).toHaveBeenCalledTimes(1));
    expect(getApiBaseUrl()).toBe("http://127.0.0.1:8765");
    expect(open).not.toHaveBeenCalled();

    cleanup();
    window.localStorage.clear();
    const fetchIncomplete = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ status: "healthy" }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ ready_score: 60 }) });
    vi.stubGlobal("fetch", fetchIncomplete);
    const open2 = vi.fn();
    render(<Harness onOpenWizard={open2} onConnected={vi.fn()} />);
    await waitFor(() => expect(open2).toHaveBeenCalledTimes(1));
  });
});
