"""Host path guard rejecting OS/credential directories and enforcing allowed roots."""

from pathlib import Path

from aria.domain.dlp import is_blocked_host_dir


def validate_host_path(path: Path, allowed_roots: tuple[Path, ...] = ()) -> Path:
    """Resolve and verify a host path is not an OS/credential directory or outside allowed roots."""
    if is_blocked_host_dir(str(path)):
        raise PermissionError(f"Access to sensitive host directory is forbidden: {path}")
    resolved = path.expanduser().resolve()
    if is_blocked_host_dir(str(resolved)):
        raise PermissionError(f"Access to sensitive host directory is forbidden: {resolved}")
    if allowed_roots:
        resolved_roots = [r.expanduser().resolve() for r in allowed_roots]
        if not any(resolved.is_relative_to(r) for r in resolved_roots):
            raise PermissionError(f"Workspace path must reside under allowed roots: {resolved}")
    return resolved
