export type ClientOs = "macOS" | "Windows" | "Linux";

/**
 * Installers are fetched from the public GitHub repo, not aria.dirzaaulia.com:
 * the web origin sits behind Cloudflare Access, which answers unauthenticated
 * curl/irm requests with an HTML sign-in page.
 */
export const INSTALLER_RAW_BASE = "https://raw.githubusercontent.com/dirzaaulia/ARIA/master/apps/web/public";

export function detectClientOs(userAgent?: string): ClientOs {
  const raw = userAgent ?? (typeof navigator === "undefined" ? undefined : navigator.userAgent);
  if (raw === undefined) return "macOS";
  const ua = raw.toLowerCase();
  if (ua.includes("win")) return "Windows";
  if (ua.includes("mac")) return "macOS";
  return "Linux";
}

/** Download to a file, refuse HTML or anything without the expected header, then run. */
export function installCommand(os: ClientOs): string {
  if (os === "Windows") {
    return (
      `$f = Join-Path $env:TEMP 'aria-install.ps1'; ` +
      `Invoke-WebRequest '${INSTALLER_RAW_BASE}/install.ps1' -UseBasicParsing -OutFile $f; ` +
      `if (-not ((Get-Content $f -TotalCount 1) -like '# A.R.I.A.*')) ` +
      `{ Remove-Item $f; throw 'A.R.I.A.: download is not the installer script; nothing was run.' }; ` +
      `powershell -NoProfile -ExecutionPolicy Bypass -File $f; Remove-Item $f`
    );
  }
  return (
    `f="$(mktemp)"; if curl -fsSL '${INSTALLER_RAW_BASE}/install.sh' -o "$f" ` +
    `&& head -n1 "$f" | grep -q '^#!' && ! grep -qi '<html' "$f"; then bash "$f"; ` +
    `else echo 'A.R.I.A.: download failed or is not a shell script; nothing was run.' >&2; fi; rm -f "$f"`
  );
}

export function installerDownloadHref(os: ClientOs): string {
  if (os === "Windows") return "/ARIA-Setup-Windows.cmd";
  if (os === "macOS") return "/ARIA-Setup-macOS.command";
  return "";
}
