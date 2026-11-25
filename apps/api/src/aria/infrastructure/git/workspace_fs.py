"""Cross-platform host folder browser, workspace file explorer, and git clone helper."""

import asyncio
import os
import string
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

from aria.domain.entities import FileTreeNode, HostDirEntry

_IGNORED = {
    ".git",
    ".gradle",
    ".idea",
    "build",
    "node_modules",
    ".venv",
    ".next",
    "__pycache__",
    ".aria-worktrees",
}


def browse_directories(path: str | None = None) -> dict[str, Any]:
    """Lists directories on the local host (Windows drives or macOS/Linux paths)."""
    if not path or not path.strip():
        if sys.platform == "win32":
            drives = [f"{d}:\\" for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
            entries = [HostDirEntry(name=d, path=d, is_git_repo=False) for d in drives]
            home = str(Path.home())
            return {
                "current": "",
                "parent": "",
                "home": home,
                "entries": [{"name": e.name, "path": e.path, "is_git_repo": e.is_git_repo} for e in entries],
            }
        target = Path.home()
    else:
        target = Path(path).expanduser().resolve()

    if not target.exists() or not target.is_dir():
        target = Path.home()

    parent = str(target.parent) if target.parent != target else ""
    items: list[HostDirEntry] = []
    try:
        for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith(".") and child.name != ".git":
                continue
            if child.is_dir():
                items.append(
                    HostDirEntry(name=child.name, path=str(child), is_git_repo=(child / ".git").exists())
                )
    except PermissionError:
        pass
    return {
        "current": str(target),
        "parent": parent,
        "home": str(Path.home()),
        "entries": [{"name": e.name, "path": e.path, "is_git_repo": e.is_git_repo} for e in items[:150]],
    }


def list_workspace_tree(root: Path, query: str = "", limit: int = 350) -> list[dict[str, Any]]:
    resolved = root.resolve()
    if not resolved.exists():
        return []
    q = query.strip().lower()
    nodes: list[FileTreeNode] = []
    for p in sorted(resolved.rglob("*"), key=lambda item: (not item.is_dir(), item.as_posix().lower())):
        if len(nodes) >= limit:
            break
        if any(part in _IGNORED for part in p.parts):
            continue
        rel = p.relative_to(resolved).as_posix()
        if q and q not in rel.lower():
            continue
        nodes.append(FileTreeNode(path=rel, name=p.name, is_dir=p.is_dir()))
    return [{"path": n.path, "name": n.name, "is_dir": n.is_dir} for n in nodes]


def _safe_resolve(root: Path, rel_path: str) -> Path:
    resolved_root = root.resolve()
    target = (resolved_root / rel_path).resolve()
    if not target.is_relative_to(resolved_root):
        raise PermissionError("Path traversal outside workspace root is forbidden")
    return target


def read_workspace_file(root: Path, rel_path: str) -> str:
    target = _safe_resolve(root, rel_path)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {rel_path}")
    return target.read_text(encoding="utf-8", errors="ignore")


def write_workspace_file(root: Path, rel_path: str, content: str) -> None:
    target = _safe_resolve(root, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


async def clone_git_repository(
    repo_url: str, target_parent: Path, folder_name: str = "", username: str = "", token: str = ""
) -> Path:
    parent = target_parent.expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    name = folder_name.strip() or repo_url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
    dest = parent / name
    if dest.exists():
        raise FileExistsError(f"Destination already exists: {dest}")

    clone_url = repo_url.strip()
    if token.strip() and clone_url.startswith("https://"):
        user_part = quote(username.strip() or "x-token-auth", safe="")
        tok_part = quote(token.strip(), safe="")
        clone_url = clone_url.replace("https://", f"https://{user_part}:{tok_part}@", 1)

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    proc = await asyncio.create_subprocess_exec(
        "git",
        "clone",
        clone_url,
        str(dest),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=180.0)
    if proc.returncode != 0:
        msg = out.decode(errors="ignore").replace(token, "***") if token else out.decode(errors="ignore")
        raise RuntimeError(f"Git clone failed: {msg.strip()}")
    return dest
