"""Cross-platform native OS folder picker dialog for Windows and macOS Local modes."""

import os
import subprocess
import sys
from typing import Any


def pick_native_folder() -> dict[str, Any]:
    """Open native Finder (macOS) or Explorer (Windows) folder dialog on local host."""
    if sys.platform == "darwin":
        script = 'POSIX path of (choose folder with prompt "Select A.R.I.A. Workspace Folder")'
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=90)
        if proc.returncode != 0:
            return {"supported": True, "cancelled": True, "path": None}
        chosen = proc.stdout.strip().rstrip("/") or "/"
        return {"supported": True, "cancelled": False, "path": chosen}

    if sys.platform == "win32":
        ps_cmd = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$f.Description = 'Select A.R.I.A. Workspace Folder'; "
            "$f.UseDescriptionForTitle = $true; "
            "if ($f.ShowDialog() -eq 'OK') { Write-Output $f.SelectedPath }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=90,
        )
        chosen = proc.stdout.strip()
        if proc.returncode != 0 or not chosen:
            return {"supported": True, "cancelled": True, "path": None}
        return {"supported": True, "cancelled": False, "path": chosen}

    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        proc = subprocess.run(
            ["zenity", "--file-selection", "--directory", "--title=Select A.R.I.A. Workspace Folder"],
            capture_output=True,
            text=True,
            timeout=90,
        )
        chosen = proc.stdout.strip()
        return {"supported": True, "cancelled": not bool(chosen), "path": chosen or None}

    return {
        "supported": False,
        "cancelled": False,
        "path": None,
        "detail": "Native OS folder picker is available in Local Windows/macOS mode.",
    }
