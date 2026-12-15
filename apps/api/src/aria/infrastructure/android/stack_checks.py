"""Monorepo-aware project target discovery and automated stack checks."""

import asyncio
import json
import re
import shutil
import sys
from pathlib import Path

from aria.infrastructure.tools.android_tools import resolve_android_cli

IS_WIN = sys.platform == "win32"


async def run_check_cmd(
    cwd: Path,
    *cmd: str,
    timeout: float = 120.0,  # noqa: ASYNC109 - bounds the subprocess wait below
) -> tuple[int, str]:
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


def detect_dir_stack(directory: Path) -> str:
    if any(
        (directory / f).exists()
        for f in ("settings.gradle.kts", "build.gradle.kts", "settings.gradle", "build.gradle")
    ):
        return "android-kmp"
    if (directory / "pyproject.toml").exists():
        return "python"
    if (directory / "tsconfig.json").exists() or (directory / "package.json").exists():
        return "typescript"
    return "generic"


def discover_project_targets(workspace_path: Path) -> list[tuple[str, Path]]:
    root_stack = detect_dir_stack(workspace_path)
    if root_stack != "generic":
        return [(root_stack, workspace_path)]

    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    candidates: list[Path] = []
    for base_name in ("apps", "packages", "services", "modules"):
        sub = workspace_path / base_name
        if sub.is_dir():
            candidates.extend(sorted(p for p in sub.iterdir() if p.is_dir()))
    for direct in ("backend", "frontend", "android", "api", "web"):
        d = workspace_path / direct
        if d.is_dir():
            candidates.append(d)

    for c in candidates:
        resolved = c.resolve()
        if resolved in seen:
            continue
        st = detect_dir_stack(resolved)
        if st != "generic":
            seen.add(resolved)
            found.append((st, resolved))
    return found


def parse_gradle_modules(project_dir: Path) -> list[str]:
    for fname in ("settings.gradle.kts", "settings.gradle"):
        sf = project_dir / fname
        if sf.is_file():
            txt = sf.read_text(encoding="utf-8", errors="ignore")
            mods = re.findall(r'["\'](:[^"\']+)["\']', txt)
            if mods:
                return mods
    return []


async def verify_python_dir(project_dir: Path) -> tuple[bool, list[str], list[str]]:
    checks: list[str] = []
    outputs: list[str] = []
    passed = True
    uv_bin = shutil.which("uv")
    prefix = [uv_bin, "run"] if uv_bin else []
    py_txt = (project_dir / "pyproject.toml").read_text(encoding="utf-8", errors="ignore")

    if prefix or shutil.which("ruff"):
        code, out = await run_check_cmd(project_dir, *prefix, "ruff", "check", ".")
        checks.append(f"ruff({project_dir.name})")
        outputs.append(out[-700:])
        passed = passed and (code == 0)
    if "pyright" in py_txt and (prefix or shutil.which("pyright")):
        code, out = await run_check_cmd(project_dir, *prefix, "pyright")
        checks.append(f"pyright({project_dir.name})")
        outputs.append(out[-700:])
        passed = passed and (code == 0)
    if (project_dir / "tests").is_dir() and (prefix or shutil.which("pytest")):
        code, out = await run_check_cmd(project_dir, *prefix, "pytest", "-q")
        checks.append(f"pytest({project_dir.name})")
        outputs.append(out[-700:])
        passed = passed and (code == 0)
    return passed, checks, outputs


async def verify_typescript_dir(project_dir: Path) -> tuple[bool, list[str], list[str]]:
    checks: list[str] = []
    outputs: list[str] = []
    passed = True
    npx_bin = shutil.which("npx")
    npm_bin = shutil.which("npm")

    if (project_dir / "tsconfig.json").exists() and npx_bin:
        code, out = await run_check_cmd(project_dir, npx_bin, "tsc", "--noEmit")
        checks.append(f"tsc({project_dir.name})")
        outputs.append(out[-700:])
        passed = passed and (code == 0)

    pkg_path = project_dir / "package.json"
    if pkg_path.is_file() and npm_bin:
        try:
            scripts = json.loads(pkg_path.read_text(encoding="utf-8", errors="ignore")).get("scripts", {})
        except Exception:
            scripts = {}
        if "lint" in scripts:
            code, out = await run_check_cmd(project_dir, npm_bin, "run", "lint")
            checks.append(f"lint({project_dir.name})")
            outputs.append(out[-700:])
            passed = passed and (code == 0)
        test_cmd = str(scripts.get("test", ""))
        if test_cmd and "no test specified" not in test_cmd:
            code, out = await run_check_cmd(project_dir, npm_bin, "test")
            checks.append(f"test({project_dir.name})")
            outputs.append(out[-700:])
            passed = passed and (code == 0)
    return passed, checks, outputs


async def verify_android_dir(project_dir: Path) -> tuple[bool, list[str], list[str]]:
    checks: list[str] = []
    outputs: list[str] = []
    passed = True
    gradlew = project_dir / ("gradlew.bat" if IS_WIN else "gradlew")
    if gradlew.exists():
        mods = parse_gradle_modules(project_dir)
        task = ":composeApp:compileKotlinMetadata" if ":composeApp" in mods else "testDebugUnitTest"
        if not mods:
            task = "test"
        cmd = [str(gradlew), task, "--no-daemon"] if IS_WIN else ["sh", str(gradlew), task, "--no-daemon"]
        code, out = await run_check_cmd(project_dir, *cmd, timeout=180.0)
        checks.append(f"gradle({task})")
        outputs.append(out[-1000:])
        passed = passed and (code == 0)

    android_cli = resolve_android_cli()
    if android_cli and (project_dir / ".git").exists():
        st_code, st_out = await run_check_cmd(project_dir, "git", "status", "--porcelain", timeout=5.0)
        if st_code == 0:
            kt_files = [
                ln[3:].strip().strip('"')
                for ln in st_out.splitlines()
                if ln[3:].strip().strip('"').endswith(".kt")
            ][:3]
            if kt_files:
                chk_code, _ = await run_check_cmd(project_dir, android_cli, "studio", "check", timeout=8.0)
                if chk_code == 0:
                    for kt in kt_files:
                        ac, ao = await run_check_cmd(
                            project_dir, android_cli, "studio", "analyze-file", kt, timeout=20.0
                        )
                        checks.append(f"studio({Path(kt).name})")
                        outputs.append(ao[-500:])
                        passed = passed and (ac == 0)
    return passed, checks, outputs
