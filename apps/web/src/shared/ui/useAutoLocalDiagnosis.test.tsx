import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl, setApiBaseUrl } from "@/shared/api/client";
import { useAutoLocalDiagnosis } from "./useAutoLocalDiagnosis";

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

  it("keeps remote origin on Cloud without hijacking to 127.0.0.1 or opening wizard", async () => {
    const fetchSpy = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: "healthy" }) });
    vi.stubGlobal("fetch", fetchSpy);
    const open = vi.fn();
    const conn = vi.fn();
    render(<Harness onOpenWizard={open} onConnected={conn} host="aria.dirzaaulia.com" />);

    await new Promise((r) => setTimeout(r, 30));
    expect(getApiBaseUrl()).toBe("");
    expect(open).not.toHaveBeenCalled();
    expect(conn).not.toHaveBeenCalled();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("auto-heals stale local base on remote origin when no local token is saved", () => {
    setApiBaseUrl("http://127.0.0.1:8765");
    const open = vi.fn();
    const conn = vi.fn();
    render(<Harness onOpenWizard={open} onConnected={conn} host="aria.dirzaaulia.com" />);

    expect(getApiBaseUrl()).toBe("");
    expect(conn).toHaveBeenCalledTimes(1);
    expect(open).not.toHaveBeenCalled();
  });

  it("runs diagnosis on localhost and opens wizard when ready_score < 100", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ status: "healthy" }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ ready_score: 60 }) });
    vi.stubGlobal("fetch", fetchMock);
    const open = vi.fn();
    render(<Harness onOpenWizard={open} onConnected={vi.fn()} host="localhost" />);

    await waitFor(() => expect(open).toHaveBeenCalledTimes(1));
  });
});
