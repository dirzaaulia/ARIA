import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ariaApi } from "@/shared/api/client";
import { INSTALLER_RAW_BASE } from "./installCommands";
import { LocalDiagnosticWizard } from "./LocalDiagnosticWizard";
import { PREFER_REMOTE_KEY } from "./useAutoLocalDiagnosis";

describe("LocalDiagnosticWizard", () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("shows 1-line command, download link, and Stay on Remote option when offline", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("Connection refused")));
    const onClose = vi.fn();

    render(<LocalDiagnosticWizard open={true} onClose={onClose} onConnected={vi.fn()} />);
    expect(await screen.findByText(/Waiting for local runner on 127\.0\.0\.1:8765/i)).toBeTruthy();
    expect(screen.getByText((text) => text.startsWith('f="$(mktemp)"') && text.includes(`${INSTALLER_RAW_BASE}/install.sh`))).toBeTruthy();
    const dlLink = screen.getByRole("link", { name: /Download 1-Click Installer/i });
    expect(dlLink.getAttribute("href")).toBe("/ARIA-Setup-macOS.command");

    fireEvent.click(screen.getByRole("button", { name: /Stay on Remote Server/i }));
    expect(window.localStorage.getItem(PREFER_REMOTE_KEY)).toBe("1");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("detects running local runner and renders full /api/system/diagnose checklist", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ os: "darwin", work_privacy_mode: true }),
      })
    );
    window.localStorage.setItem("aria_api_base", "http://127.0.0.1:8765");
    vi.spyOn(ariaApi, "diagnoseSystem").mockResolvedValue({
      os: "darwin",
      hostname: "macbook",
      python: "3.13.5",
      work_privacy_mode: true,
      service_installed: true,
      database: { backend: "sqlite", ok: true, local_only: true },
      checks: [
        {
          id: "ollama",
          label: "Local Ollama ($0 Offline)",
          status: "opt",
          detail: "Not running on 127.0.0.1:11434",
          fix_cmd: "brew install ollama && ollama pull qwen2.5-coder:7b",
        },
        {
          id: "git",
          label: "Git Worktree CLI",
          status: "ok",
          detail: "/usr/bin/git",
          fix_cmd: null,
        },
      ],
      ready_score: 100,
      summary: "Ready to code on this machine.",
    });

    const onClose = vi.fn();
    render(<LocalDiagnosticWizard open={true} onClose={onClose} onConnected={vi.fn()} />);

    expect(await screen.findByText(/Local Runner Online/i)).toBeTruthy();
    expect(await screen.findByText(/Readiness: 100%/i)).toBeTruthy();
    expect(screen.getByText("Local Ollama ($0 Offline)")).toBeTruthy();
    expect(screen.getByText("Git Worktree CLI")).toBeTruthy();
    expect(screen.getByText("Auto-Start: ON")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Start Coding on This Machine/i }));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });
});
