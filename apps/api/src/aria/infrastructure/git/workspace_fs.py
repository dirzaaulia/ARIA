"""Cross-platform host folder browser, lazy workspace tree explorer, and git clone helper."""

import asyncio
import base64
import os
import string
import sys
from pathlib import Path
from typing import Any

from aria.domain.dlp import is_blocked_host_dir
from aria.domain.entities import FileTreeNode, HostDirEntry
from aria.infrastructure.git.workspace_guard import validate_host_path

_MAX_READ_BYTES = 2 * 1024 * 1024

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


def browse_directories(
    path: str | None = None, allowed_roots: tuple[Path, ...] = ()
) -> dict[str, Any]:
    """Lists directories on the local host (Windows drives or macOS/Linux paths)."""
    if not path or not path.strip():
        if allowed_roots:
            target = allowed_roots[0].expanduser().resolve()
            target.mkdir(parents=True, exist_ok=True)
        elif sys.platform == "win32":
            drives = [f"{d}:\\" for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
            entries = [HostDirEntry(name=d, path=d, is_git_repo=False) for d in drives]
            return {
                "current": "",
                "parent": "",
                "home": str(Path.home()),
                "entries": [{"name": e.name, "path": e.path, "is_git_repo": e.is_git_repo} for e in entries],
            }
        else:
            target = Path.home()
    else:
        target = validate_host_path(Path(path), allowed_roots)

    if not target.exists() or not target.is_dir():
        target = allowed_roots[0].expanduser().resolve() if allowed_roots else Path.home()

    parent_path = target.parent
    allow_parent = parent_path != target and (
        not allowed_roots or any(parent_path.resolve().is_relative_to(r) for r in allowed_roots)
    )
    parent = str(parent_path) if allow_parent and not is_blocked_host_dir(str(parent_path)) else ""
    items: list[HostDirEntry] = []
    try:
        for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith(".") or is_blocked_host_dir(str(child)):
                continue
            if child.is_dir():
                items.append(
                    HostDirEntry(name=child.name, path=str(child), is_git_repo=(child / ".git").exists())
                )
    except PermissionError:
        pass
    home_val = str(allowed_roots[0]) if allowed_roots else str(Path.home())
    return {
        "current": str(target),
        "parent": parent,
        "home": home_val,
        "entries": [{"name": e.name, "path": e.path, "is_git_repo": e.is_git_repo} for e in items[:150]],
    }


def _safe_resolve(root: Path, rel_path: str) -> Path:
    resolved_root = root.resolve()
    target = (resolved_root / rel_path).resolve()
    if not target.is_relative_to(resolved_root):
        raise PermissionError("Path traversal outside workspace root is forbidden")
    return target


def _dir_has_visible_children(directory: Path) -> bool:
    try:
        for child in directory.iterdir():
            if child.name not in _IGNORED:
                return True
    except PermissionError:
        return False
    return False


def _node_dict(n: FileTreeNode) -> dict[str, Any]:
    return {"path": n.path, "name": n.name, "is_dir": n.is_dir, "has_children": n.has_children}


def list_workspace_children(root: Path, subpath: str = "") -> list[dict[str, Any]]:
    """Lists immediate children of `subpath` inside `root` for lazy IDE tree expansion."""
    resolved = root.resolve()
    if not resolved.exists():
        return []
    target = _safe_resolve(resolved, subpath) if subpath.strip() else resolved
    if not target.is_dir():
        return []
    nodes: list[FileTreeNode] = []
    try:
        children = sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    except PermissionError:
        return []
    for p in children:
        if p.name in _IGNORED:
            continue
        rel = p.relative_to(resolved).as_posix()
        is_dir = p.is_dir()
        nodes.append(
            FileTreeNode(
                path=rel,
                name=p.name,
                is_dir=is_dir,
                has_children=_dir_has_visible_children(p) if is_dir else False,
            )
        )
    return [_node_dict(n) for n in nodes]


def search_workspace_tree(root: Path, query: str, limit: int = 250) -> list[dict[str, Any]]:
    """Performs bounded recursive filtering across visible files and directories."""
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
        is_dir = p.is_dir()
        nodes.append(FileTreeNode(path=rel, name=p.name, is_dir=is_dir, has_children=is_dir))
    return [_node_dict(n) for n in nodes]


def list_workspace_tree(
    root: Path, query: str = "", subpath: str = "", limit: int = 250
) -> list[dict[str, Any]]:
    """Unified tree entry point: lazy folder children when `q` is empty, filtered search when `q` is set."""
    if query.strip():
        return search_workspace_tree(root, query, limit=limit)
    return list_workspace_children(root, subpath)


def create_workspace_entry(root: Path, rel_path: str, is_dir: bool) -> dict[str, Any]:
    target = _safe_resolve(root, rel_path)
    if target.exists():
        raise FileExistsError(f"Already exists: {rel_path}")
    if is_dir:
        target.mkdir(parents=True, exist_ok=False)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
    return {"path": rel_path, "name": target.name, "is_dir": is_dir, "has_children": False}


def rename_workspace_entry(root: Path, old_rel: str, new_rel: str) -> dict[str, Any]:
    src = _safe_resolve(root, old_rel)
    dst = _safe_resolve(root, new_rel)
    if not src.exists():
        raise FileNotFoundError(f"Source does not exist: {old_rel}")
    if dst.exists():
        raise FileExistsError(f"Destination already exists: {new_rel}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    is_dir = dst.is_dir()
    return {
        "path": new_rel,
        "name": dst.name,
        "is_dir": is_dir,
        "has_children": _dir_has_visible_children(dst) if is_dir else False,
    }


def read_workspace_file(root: Path, rel_path: str) -> str:
    target = _safe_resolve(root, rel_path)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {rel_path}")
    if target.stat().st_size > _MAX_READ_BYTES:
        raise ValueError(f"File exceeds 2 MB read limit: {rel_path}")
    return target.read_text(encoding="utf-8", errors="ignore")


def write_workspace_file(root: Path, rel_path: str, content: str) -> None:
    target = _safe_resolve(root, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


async def clone_git_repository(
    repo_url: str,
    target_parent: Path,
    folder_name: str = "",
    username: str = "",
    token: str = "",
    allowed_roots: tuple[Path, ...] = (),
) -> Path:
    clone_url = repo_url.strip()
    if clone_url.startswith("-") or not clone_url.startswith(("https://", "http://", "ssh://", "git@")):
        raise ValueError("Invalid repository URL scheme; use https://, http://, ssh://, or git@")

    parent = validate_host_path(target_parent, allowed_roots)
    parent.mkdir(parents=True, exist_ok=True)
    raw_name = folder_name.strip() or clone_url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
    if not raw_name or Path(raw_name).is_absolute() or any(sep in raw_name for sep in ("/", "\\", "..")):
        raise PermissionError("Invalid folder_name: traversal or path separators are forbidden")
    dest = (parent / raw_name).resolve()
    if not dest.is_relative_to(parent) or dest == parent:
        raise PermissionError("Clone destination escapes selected parent directory")
    if dest.exists():
        raise FileExistsError(f"Destination already exists: {dest}")
    git_args = ["git"]
    if token.strip() and clone_url.startswith("https://"):
        raw_creds = f"{username.strip() or 'x-token-auth'}:{token.strip()}".encode()
        b64_creds = base64.b64encode(raw_creds).decode("ascii")
        git_args.extend(["-c", f"http.extraHeader=Authorization: Basic {b64_creds}"])
    git_args.extend(["clone", clone_url, str(dest)])

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    proc = await asyncio.create_subprocess_exec(
        *git_args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=180.0)
    if proc.returncode != 0:
        msg = out.decode(errors="ignore").replace(token, "***") if token else out.decode(errors="ignore")
        raise RuntimeError(f"Git clone failed: {msg.strip()}")
    return dest
