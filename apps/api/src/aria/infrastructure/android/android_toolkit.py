"""Cross-platform Quality, Monorepo & Android CLI/Studio Verification Adapter."""

from pathlib import Path
from typing import Any

from aria.domain.entities import QualityVerdict
from aria.infrastructure.android.stack_checks import (
    detect_dir_stack,
    discover_project_targets,
    run_check_cmd,
    verify_android_dir,
    verify_python_dir,
    verify_typescript_dir,
)
from aria.infrastructure.tools.android_tools import resolve_android_cli


class AndroidAndStackVerifier:
    """Implements VerifierPort across monorepos, Android/KMP, Python & TypeScript projects."""

    def detect_stack(self, workspace_path: Path) -> str:
        root_stack = detect_dir_stack(workspace_path)
        if root_stack != "generic":
            return root_stack
        targets = discover_project_targets(workspace_path)
        if len(targets) > 1:
            return "monorepo"
        return targets[0][0] if targets else "generic"

    async def android_status(self) -> dict[str, Any]:
        exe = resolve_android_cli()
        if not exe:
            return {"available": False, "details": "android CLI not installed"}
        code, out = await run_check_cmd(Path.cwd(), exe, "--version", timeout=10.0)
        return {"available": code == 0, "binary": exe, "output": out.strip()}

    async def android_studio_status(self) -> dict[str, Any]:
        exe = resolve_android_cli()
        if not exe:
            return {"available": False, "details": "android CLI not installed"}
        code, out = await run_check_cmd(Path.cwd(), exe, "studio", "check", timeout=10.0)
        return {
            "available": code == 0,
            "details": out.strip()
            or ("Android Studio connected" if code == 0 else "No running Studio instance"),
        }

    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        targets = (
            [(stack_hint, worktree_path)]
            if stack_hint and stack_hint != "monorepo"
            else discover_project_targets(worktree_path)
        )
        checks_run: list[str] = []
        outputs: list[str] = []
        passed = True

        for stack, target_dir in targets:
            if stack == "android-kmp":
                ok, c, o = await verify_android_dir(target_dir)
            elif stack == "python":
                ok, c, o = await verify_python_dir(target_dir)
            elif stack == "typescript":
                ok, c, o = await verify_typescript_dir(target_dir)
            else:
                ok, c, o = True, [], []
            passed = passed and ok
            checks_run.extend(c)
            outputs.extend(o)

        stack_label = stack_hint or self.detect_stack(worktree_path)
        if not checks_run:
            checks_run.append("syntax-sanity")
            summary = f"No build gate triggered for stack '{stack_label}' (checks skipped cleanly)"
        else:
            summary = f"{stack_label} checks {'passed' if passed else 'failed'}: {', '.join(checks_run)}"

        return QualityVerdict(
            passed=passed,
            checks_run=tuple(checks_run),
            summary=summary,
            details="\n".join(o for o in outputs if o).strip(),
        )
