"""Local ~/.aria/local.env management, TCP probe, and `aria open` launcher."""

import argparse
import os
import secrets
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path


def home_aria_dir() -> Path:
    d = Path.home() / ".aria"
    d.mkdir(parents=True, exist_ok=True)
    return d


def parse_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def ensure_local_env(aria_dir: Path | None = None) -> tuple[Path, str]:
    root = aria_dir or home_aria_dir()
    root.mkdir(parents=True, exist_ok=True)
    env_file = root / "local.env"
    parsed = parse_env_file(env_file)
    token = parsed.get("ARIA_API_TOKEN") or os.environ.get("ARIA_API_TOKEN", "")
    if not token:
        token = secrets.token_urlsafe(24)
        lines = [
            "# A.R.I.A. standalone local runner configuration (zero-clone mode)",
            f"ARIA_API_TOKEN={token}",
            "# Optional $0 keys (Ollama local is auto-detected at 127.0.0.1:11434):",
            "# GROQ_API_KEY=",
            "# SAMBANOVA_API_KEY=",
        ]
        existing = env_file.read_text(encoding="utf-8", errors="ignore") if env_file.is_file() else ""
        prefix = f"{existing.rstrip()}\n" if existing.strip() else ""
        env_file.write_text(prefix + "\n".join(lines) + "\n", encoding="utf-8")
        if sys.platform != "win32":
            os.chmod(env_file, 0o600)
    return env_file, token


def build_pair_url(web_url: str, port: int, token: str) -> str:
    base = web_url.rstrip("/")
    local = f"http://127.0.0.1:{port}"
    return f"{base}/#local={local}&token={token}" if token else f"{base}/#local={local}"


def probe_tcp(host: str, port: int, timeout_s: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


def cmd_open(args: argparse.Namespace) -> int:
    port = int(getattr(args, "port", 8765))
    web_url = str(getattr(args, "web_url", "https://aria.dirzaaulia.com")).rstrip("/")
    _, token = ensure_local_env()
    if not probe_tcp("127.0.0.1", port):
        if not getattr(args, "start", False):
            print(
                f"Local A.R.I.A. runner is not listening on 127.0.0.1:{port}. "
                "Run `aria start --work` or pass `aria open --start`.",
                file=sys.stderr,
            )
            return 1
        mode_flag = (
            "--strict-offline"
            if getattr(args, "strict_offline", False)
            else ("--personal" if getattr(args, "personal", False) else "--work")
        )
        subprocess.Popen(
            [sys.executable, "-m", "aria.cli", "start", mode_flag, "--port", str(port), "--web-url", web_url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(25):
            if probe_tcp("127.0.0.1", port):
                break
            time.sleep(0.4)
        else:
            print(f"Timed out waiting for local runner on 127.0.0.1:{port}.", file=sys.stderr)
            return 1
    pair_url = build_pair_url(web_url, port, token)
    print(f"Opening local owner session: {web_url}/#local=http://127.0.0.1:{port}&token=[REDACTED]")
    webbrowser.open(pair_url)
    return 0
