import { describe, expect, it } from "vitest";
import { INSTALLER_RAW_BASE, detectClientOs, installCommand, installerDownloadHref } from "./installCommands";

describe("installCommands", () => {
  it("detects the client OS from the user agent", () => {
    expect(detectClientOs("Mozilla/5.0 (Windows NT 10.0; Win64; x64)")).toBe("Windows");
    expect(detectClientOs("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)")).toBe("macOS");
    expect(detectClientOs("Mozilla/5.0 (X11; Linux x86_64)")).toBe("Linux");
  });

  it("never pipes a download straight into a shell", () => {
    for (const os of ["macOS", "Linux", "Windows"] as const) {
      const cmd = installCommand(os);
      expect(cmd).toContain(INSTALLER_RAW_BASE);
      expect(cmd).not.toContain("aria.dirzaaulia.com");
      expect(cmd).not.toMatch(/\|\s*(bash|sh|iex)\b/);
    }
  });

  it("validates the downloaded file before running it", () => {
    const sh = installCommand("Linux");
    expect(sh).toContain("curl -fsSL");
    expect(sh).toContain("grep -q '^#!'");
    expect(sh).toContain("<html");
    expect(installCommand("Windows")).toContain("-like '# A.R.I.A.*'");
  });

  it("offers a 1-click installer only where one exists", () => {
    expect(installerDownloadHref("Windows")).toBe("/ARIA-Setup-Windows.cmd");
    expect(installerDownloadHref("macOS")).toBe("/ARIA-Setup-macOS.command");
    expect(installerDownloadHref("Linux")).toBe("");
  });
});
