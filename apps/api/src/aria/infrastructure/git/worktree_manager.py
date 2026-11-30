"""Git Worktree Manager implementing isolated per-mission coding workspaces."""

import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from aria.domain.entities import FileDiffPair, WorktreeChangedFile, WorktreeSession

logger = logging.getLogger("aria.git_worktree")


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=False)


class GitWorktreeManager:
    """Implements WorkspacePort using Git worktrees inside <repo>/.aria-worktrees/<mission_id>."""

    def __init__(
        self,
        folder_name: str = ".aria-worktrees",
        protected_branches: frozenset[str] = frozenset(),
    ) -> None:
        self._folder_name = folder_name
        self._protected_branches = frozenset(b.strip().lower() for b in protected_branches if b.strip())

    def is_git_repo(self, repo_root: Path) -> bool:
        return (repo_root / ".git").exists()

    def create_worktree(self, mission_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        resolved = repo_root.resolve()
        if not self.is_git_repo(resolved):
            return WorktreeSession(
                mission_id=mission_id,
                workspace_id=workspace_id,
                repo_root=resolved,
                worktree_path=resolved,
                branch_name="HEAD",
                base_commit="no-git",
            )

        base_res = _run_git(resolved, "rev-parse", "HEAD")
        base_commit = base_res.stdout.strip() or "HEAD"
        if base_res.returncode != 0:
            return WorktreeSession(
                mission_id=mission_id,
                workspace_id=workspace_id,
                repo_root=resolved,
                worktree_path=resolved,
                branch_name="HEAD",
                base_commit="unborn",
            )

        wt_root = resolved / self._folder_name
        wt_root.mkdir(parents=True, exist_ok=True)
        self._ensure_local_exclude(resolved)

        wt_path = wt_root / mission_id
        branch = f"aria/{mission_id}"
        if wt_path.exists():
            _run_git(resolved, "worktree", "remove", "--force", str(wt_path))
        _run_git(resolved, "branch", "-D", branch)

        add_res = _run_git(resolved, "worktree", "add", "-b", branch, str(wt_path), "HEAD")
        if add_res.returncode != 0:
            raise RuntimeError(f"Failed to create git worktree: {add_res.stderr.strip()}")

        return WorktreeSession(
            mission_id=mission_id,
            workspace_id=workspace_id,
            repo_root=resolved,
            worktree_path=wt_path,
            branch_name=branch,
            base_commit=base_commit,
        )

    def ensure_worktree(self, key_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        resolved = repo_root.resolve()
        wt_path = resolved / self._folder_name / key_id
        branch = f"aria/{key_id}"
        if wt_path.exists() and (wt_path / ".git").exists():
            self._ensure_local_exclude(resolved)
            return WorktreeSession(
                mission_id=key_id,
                workspace_id=workspace_id,
                repo_root=resolved,
                worktree_path=wt_path,
                branch_name=branch,
                base_commit="HEAD",
            )
        return self.create_worktree(key_id, workspace_id, resolved)

    def _resolve_git_common_dir(self, repo_root: Path) -> Path:
        res = _run_git(repo_root, "rev-parse", "--git-common-dir")
        raw = res.stdout.strip()
        if res.returncode == 0 and raw:
            p = Path(raw)
            return p if p.is_absolute() else (repo_root / p).resolve()
        return repo_root / ".git"

    def _ensure_local_exclude(self, repo_root: Path) -> None:
        """Writes local exclude rules to .git/info/exclude so tracked .gitignore is never modified."""
        git_common = self._resolve_git_common_dir(repo_root)
        info_dir = git_common / "info"
        info_dir.mkdir(parents=True, exist_ok=True)
        exclude_file = info_dir / "exclude"
        existing = exclude_file.read_text(encoding="utf-8", errors="ignore") if exclude_file.is_file() else ""
        existing_lines = {ln.strip() for ln in existing.splitlines()}
        missing = [e for e in (f"{self._folder_name}/", ".aria-artifacts/") if e not in existing_lines]
        if missing:
            prefix = f"{existing.rstrip()}\n" if existing.strip() else ""
            exclude_file.write_text(prefix + "\n".join(missing) + "\n", encoding="utf-8")

    def list_changed_files(self, worktree_path: Path) -> list[WorktreeChangedFile]:
        if not worktree_path.exists() or not (worktree_path / ".git").exists():
            return []
        res = _run_git(worktree_path, "status", "--porcelain")
        if res.returncode != 0:
            return []
        status_map = {"M": "modified", "A": "added", "D": "deleted", "R": "renamed", "??": "untracked"}
        files: list[WorktreeChangedFile] = []
        for line in res.stdout.splitlines():
            m = re.match(r"^([MADRCU?!]{1,2})\s+(.+)$", line.lstrip())
            if not m:
                continue
            sc, path_str = m.group(1), m.group(2).strip().strip('"')
            if " -> " in path_str:
                path_str = path_str.split(" -> ")[-1].strip('"')
            files.append(WorktreeChangedFile(path=path_str, status=status_map.get(sc, sc)))
        return files

    def get_diff_pair(self, worktree_path: Path, file_path: str) -> FileDiffPair:
        resolved_root = worktree_path.resolve()
        target = (resolved_root / file_path).resolve()
        if not target.is_relative_to(resolved_root):
            raise PermissionError("Path traversal outside worktree is forbidden")
        head_res = _run_git(resolved_root, "show", f"HEAD:{file_path}")
        original = head_res.stdout if head_res.returncode == 0 else ""
        modified = target.read_text(encoding="utf-8", errors="ignore") if target.is_file() else ""
        return FileDiffPair(file_path=file_path, original=original, modified=modified)

    def merge_worktree(self, session: WorktreeSession, commit_message: str) -> dict[str, Any]:
        if session.worktree_path == session.repo_root:
            return {"merged": True, "note": "In-place repository without base commits"}
        if self._protected_branches:
            br_res = _run_git(session.repo_root, "rev-parse", "--abbrev-ref", "HEAD")
            cur_branch = br_res.stdout.strip()
            if br_res.returncode == 0 and cur_branch.lower() in self._protected_branches:
                return {
                    "merged": False,
                    "error": (
                        f"Blocked auto-merge into protected branch '{cur_branch}' (Work Privacy Mode). "
                        f"Switch to a feature branch first, or merge '{session.branch_name}' manually."
                    ),
                }

        self._ensure_local_exclude(session.repo_root)
        wt = session.worktree_path
        _run_git(wt, "add", "-A")
        _run_git(wt, "reset", "-q", "HEAD", "--", ".aria-artifacts")
        st = _run_git(wt, "diff", "--cached", "--name-only")
        if not st.stdout.strip():
            self.discard_worktree(session)
            return {"merged": False, "note": "No changes in worktree to merge"}

        cm = _run_git(wt, "commit", "-m", commit_message)
        if cm.returncode != 0:
            return {"merged": False, "error": cm.stderr.strip() or cm.stdout.strip()}

        mg = _run_git(session.repo_root, "merge", "--no-ff", session.branch_name, "-m", commit_message)
        if mg.returncode != 0:
            _run_git(session.repo_root, "merge", "--abort")
            return {"merged": False, "error": mg.stderr.strip() or mg.stdout.strip()}

        self.discard_worktree(session)
        return {"merged": True, "branch": session.branch_name}

    def discard_worktree(self, session: WorktreeSession) -> None:
        if session.worktree_path == session.repo_root:
            return
        _run_git(session.repo_root, "worktree", "remove", "--force", str(session.worktree_path))
        if session.worktree_path.exists():
            shutil.rmtree(session.worktree_path, ignore_errors=True)
        if session.branch_name.startswith("aria/"):
            _run_git(session.repo_root, "branch", "-D", session.branch_name)
