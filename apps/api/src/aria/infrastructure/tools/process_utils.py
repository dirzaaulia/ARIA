"""Cross-platform subprocess group launcher and tree killer to avoid zombie processes."""

import asyncio
import contextlib
import os
import signal
import subprocess
import sys
from pathlib import Path


async def spawn_in_process_group(*cmd: str, cwd: Path) -> asyncio.subprocess.Process:
    """Launch a command in its own process group/session so the full tree can be terminated."""
    kwargs: dict[str, object] = {
        "cwd": str(cwd),
        "stdout": asyncio.subprocess.PIPE,
        "stderr": asyncio.subprocess.STDOUT,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return await asyncio.create_subprocess_exec(*cmd, **kwargs)  # type: ignore[arg-type]


async def kill_process_tree(proc: asyncio.subprocess.Process) -> None:
    """Terminate a spawned process and all descendants cleanly across Windows and POSIX."""
    if proc.returncode is not None:
        return
    pid = proc.pid
    if sys.platform == "win32":
        with contextlib.suppress(Exception):
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/T",
                "/F",
                "/PID",
                str(pid),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(killer.wait(), timeout=3.0)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.killpg(os.getpgid(pid), signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError, OSError):
        proc.kill()
    with contextlib.suppress(TimeoutError, OSError):
        await asyncio.wait_for(proc.wait(), timeout=2.0)
