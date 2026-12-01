"""Metadata extraction helpers for ACP tool permission requests."""

from typing import Any


def extract_command_and_path(meta: dict[str, Any]) -> tuple[str | None, str | None]:
    """Extract shell command or file path from heterogeneous ACP raw_input/locations."""
    raw_input = meta.get("raw_input")
    cmd: str | None = None
    fpath: str | None = None
    if isinstance(raw_input, dict):
        for key in ("command", "cmd", "CommandLine", "script"):
            val = raw_input.get(key)
            if isinstance(val, str) and val.strip():
                cmd = val.strip()
                break
        for key in ("path", "file_path", "TargetFile", "file"):
            val = raw_input.get(key)
            if isinstance(val, str) and val.strip():
                fpath = val.strip()
                break
    elif isinstance(raw_input, str) and raw_input.strip():
        cmd = raw_input.strip()
    locations = meta.get("locations") or []
    if not fpath and isinstance(locations, list) and locations:
        first = locations[0]
        fpath = getattr(first, "path", None) or (first.get("path") if isinstance(first, dict) else None)
    return cmd, fpath
