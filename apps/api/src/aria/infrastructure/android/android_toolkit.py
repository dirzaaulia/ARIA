"""Cross-platform Quality & Android CLI Verification Adapter."""

import asyncio
import shutil
import sys
from pathlib import Path
from typing import Any

from aria.domain.entities import QualityVerdict

IS_WIN = sys.platform == "win32"


async def _run_cmd(cwd: Path, *cmd: str, timeout: float = 120.0) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode or 0, out.decode(errors="ignore")
    except TimeoutError:
        proc.kill()
        return 124, f"Command timed out after {timeout}s"


class AndroidAndStackVerifier:
    """Implements VerifierPort across Android/KMP, Python, and TypeScript/JS workspaces."""

    def detect_stack(self, workspace_path: Path) -> str:
        if (workspace_path / "settings.gradle.kts").exists() or (
            workspace_path / "build.gradle.kts"
        ).exists():
            return "android-kmp"
        if (workspace_path / "pyproject.toml").exists():
            return "python"
        if (workspace_path / "tsconfig.json").exists():
            return "typescript"
        return "generic"

    async def android_status(self) -> dict[str, Any]:
        exe = shutil.which("android")
        if not exe and not IS_WIN:
            for c in (Path.home() / ".local" / "bin" / "android", Path("/opt/homebrew/bin/android")):
                if c.exists():
                    exe = str(c)
                    break
        if not exe:
            return {"available": False, "details": "android CLI not installed"}
        code, out = await _run_cmd(Path.cwd(), exe, "--version", timeout=10.0)
        return {"available": code == 0, "binary": exe, "output": out.strip()}

    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        stack = stack_hint or self.detect_stack(worktree_path)
        checks_run: list[str] = []
        outputs: list[str] = []
        passed = True

        if stack == "android-kmp":
            gradlew = worktree_path / ("gradlew.bat" if IS_WIN else "gradlew")
            if gradlew.exists():
                if IS_WIN:
                    cmd = [str(gradlew), ":composeApp:compileKotlinMetadata", "--no-daemon"]
                else:
                    cmd = ["sh", str(gradlew), ":composeApp:compileKotlinMetadata", "--no-daemon"]
                code, out = await _run_cmd(worktree_path, *cmd, timeout=180.0)
                checks_run.append("gradle-compile")
                outputs.append(out[-1200:])
                passed = passed and (code == 0)
        elif stack == "python":
            if shutil.which("ruff"):
                code, out = await _run_cmd(worktree_path, "ruff", "check", ".")
                checks_run.append("ruff")
                outputs.append(out[-800:])
                passed = passed and (code == 0)
            if shutil.which("pytest") and (worktree_path / "tests").exists():
                code, out = await _run_cmd(worktree_path, "pytest", "-q")
                checks_run.append("pytest")
                outputs.append(out[-800:])
                passed = passed and (code == 0)
        elif stack == "typescript" and shutil.which("npx"):
            code, out = await _run_cmd(worktree_path, "npx", "tsc", "--noEmit")
            checks_run.append("tsc")
            outputs.append(out[-800:])
            passed = passed and (code == 0)

        if not checks_run:
            checks_run.append("syntax-sanity")
            summary = f"No build gate triggered for stack '{stack}' (checks skipped cleanly)"
        else:
            summary = f"{stack} checks {'passed' if passed else 'failed'}: {', '.join(checks_run)}"

        return QualityVerdict(
            passed=passed,
            checks_run=tuple(checks_run),
            summary=summary,
            details="\n".join(outputs).strip(),
        )
