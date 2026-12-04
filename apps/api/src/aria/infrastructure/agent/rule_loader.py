"""Deterministic loader for workspace AGENTS.md, OpenSpec specs, and matching SKILL.md files."""

from pathlib import Path

_MAX_RULE_CHARS = 4500
_MAX_SKILL_CHARS = 2500


def _read_clipped(path: Path, limit: int) -> str:
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""
    if len(txt) <= limit:
        return txt
    return txt[:limit] + "\n...[truncated]"


def _discover_skill_dirs(cwd: Path) -> list[Path]:
    candidates = [
        cwd / ".agents" / "skills",
        cwd / ".aria" / "skills",
        Path.home() / ".gemini" / "config" / "skills",
        Path.home() / ".agents" / "skills",
    ]
    out: list[Path] = []
    for root in candidates:
        if root.is_dir():
            out.extend(p for p in sorted(root.iterdir()) if p.is_dir() and (p / "SKILL.md").is_file())
    return out


def _match_skills(cwd: Path, prompt: str, max_skills: int = 2) -> list[tuple[str, str]]:
    tokens = {w.lower().strip(".,:/?!()[]{}") for w in prompt.split() if len(w) >= 3}
    if not tokens:
        return []
    scored: list[tuple[int, str, str]] = []
    seen: set[str] = set()
    for sdir in _discover_skill_dirs(cwd):
        name = sdir.name.lower()
        if name in seen:
            continue
        seen.add(name)
        skill_md = sdir / "SKILL.md"
        head = _read_clipped(skill_md, 600).lower()
        hits = sum(1 for t in tokens if t in name or t in head)
        if hits > 0:
            scored.append((hits, sdir.name, _read_clipped(skill_md, _MAX_SKILL_CHARS)))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [(name, body) for _, name, body in scored[:max_skills]]


def load_workspace_rules_block(cwd: Path, prompt: str = "") -> str:
    """Collect AGENTS.md, .aria/rules/*.md, .openspec/specs/*.md, and matching SKILL.md."""
    sections: list[str] = []
    for rel in ("AGENTS.md", ".aria/RULES.md"):
        p = cwd / rel
        if p.is_file() and (body := _read_clipped(p, 2000)):
            sections.append(f"### {rel}\n{body}")

    rules_dir = cwd / ".aria" / "rules"
    if rules_dir.is_dir():
        for rf in sorted(rules_dir.glob("*.md"))[:4]:
            if body := _read_clipped(rf, 1000):
                sections.append(f"### .aria/rules/{rf.name}\n{body}")

    spec_dir = cwd / ".openspec" / "specs"
    if spec_dir.is_dir():
        for sf in sorted(spec_dir.glob("*.md"))[:4]:
            if body := _read_clipped(sf, 900):
                sections.append(f"### .openspec/specs/{sf.name}\n{body}")

    for sname, sbody in _match_skills(cwd, prompt):
        if sbody:
            sections.append(f"### SKILL: {sname}\n{sbody}")

    combined = "\n\n".join(sections).strip()
    if not combined:
        return ""
    if len(combined) > _MAX_RULE_CHARS:
        combined = combined[:_MAX_RULE_CHARS] + "\n...[rules truncated]"
    return "## Pinned Workspace Rules & Specs (Must Obey)\n" + combined
