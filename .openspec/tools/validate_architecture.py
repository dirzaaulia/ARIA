"""
A.R.I.A. Architectural Guardrail Validator.
Enforces Clean Architecture rules:
1. Every .py, .ts, .tsx source file must be strictly < 250 lines.
2. domain/ modules must have zero external framework/adapter imports.
"""

import ast
import sys
from pathlib import Path

MAX_LINES = 250
ROOT = Path(__file__).resolve().parents[2]
SCAN_DIRS = [ROOT / "apps" / "api" / "src", ROOT / "apps" / "web" / "src"]
ALLOWED_EXTS = {".py", ".ts", ".tsx"}
IGNORED_PARTS = {".venv", "node_modules", ".next", "__pycache__", ".git", "alembic", "generated"}
FORBIDDEN_DOMAIN_IMPORTS = {
    "fastapi", "starlette", "langgraph", "langchain", "sqlalchemy",
    "psycopg", "psycopg_pool", "acp", "mcp", "httpx", "fastembed",
    "opentelemetry", "pgvector", "aria.infrastructure", "aria.presentation",
    "aria.application",
}


def check_line_limits() -> list[str]:
    violations: list[str] = []
    for base in SCAN_DIRS:
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in ALLOWED_EXTS:
                continue
            if any(part in IGNORED_PARTS for part in p.parts):
                continue
            lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
            if lines >= MAX_LINES:
                violations.append(f"{p.relative_to(ROOT)}: {lines} lines (>= {MAX_LINES})")
    return violations


def check_domain_purity() -> list[str]:
    violations: list[str] = []
    domain_dir = ROOT / "apps" / "api" / "src" / "aria" / "domain"
    if not domain_dir.exists():
        return violations
    for py_file in domain_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for mod in modules:
                if any(mod == bad or mod.startswith(f"{bad}.") for bad in FORBIDDEN_DOMAIN_IMPORTS):
                    violations.append(f"Domain purity violation in {py_file.name}: imports '{mod}'")
    return violations


def check_openspec_presence() -> list[str]:
    errors: list[str] = []
    cfg = ROOT / ".openspec" / "config.yaml"
    specs_dir = ROOT / ".openspec" / "specs"
    if not cfg.is_file():
        errors.append("Missing .openspec/config.yaml")
    if not specs_dir.is_dir() or not any(specs_dir.glob("*.md")):
        errors.append("Missing OpenSpec specifications in .openspec/specs/*.md")
    return errors


def main() -> int:
    line_errors = check_line_limits()
    purity_errors = check_domain_purity()
    spec_errors = check_openspec_presence()
    all_errors = line_errors + purity_errors + spec_errors
    if all_errors:
        print("ARCHITECTURE VALIDATION FAILED:")
        for err in all_errors:
            print(f"  - {err}")
        return 1
    print("OK: All source files < 250 lines, domain/ 100% pure, and OpenSpec specs present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
