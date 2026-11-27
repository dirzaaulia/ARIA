"""Tree-sitter AST symbol extractor for progressive-disclosure repo maps."""

from pathlib import Path
from typing import Any

from tree_sitter_language_pack import get_parser

_EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".java": "java",
    ".swift": "swift",
}

_SYMBOL_NODES = {
    "class_definition",
    "function_definition",
    "async_function_definition",
    "class_declaration",
    "function_declaration",
    "interface_declaration",
    "method_declaration",
    "object_declaration",
    "export_statement",
}


_CONTAINER_NODES = {"module", "program", "source_file", "class_body", "block", "class_definition"}


def _collect_nodes(node: Any, out: list[str], limit: int) -> None:
    if len(out) >= limit:
        return
    if node.type in _SYMBOL_NODES:
        name_node = node.child_by_field_name("name")
        if name_node is not None and name_node.text:
            label = f"{node.type.split('_')[0]} {name_node.text.decode('utf-8', errors='ignore')}"
            if label not in out:
                out.append(label[:70])
        elif node.type == "export_statement":
            for child in node.children:
                _collect_nodes(child, out, limit)
            return
    for child in node.children:
        if len(out) >= limit:
            break
        if child.type in _SYMBOL_NODES or child.type in _CONTAINER_NODES or node.type in _CONTAINER_NODES:
            _collect_nodes(child, out, limit)


def extract_ast_symbols(path: Path, max_symbols: int = 8) -> list[str]:
    """Extracts top-level symbol names using tree-sitter, falling back gracefully on error."""
    lang = _EXT_TO_LANG.get(path.suffix.lower())
    if not lang:
        return []
    try:
        raw = path.read_bytes()[:65536]
        parser = get_parser(lang)  # type: ignore[arg-type]
        tree = parser.parse(raw)
        symbols: list[str] = []
        _collect_nodes(tree.root_node, symbols, max_symbols)
        return symbols
    except Exception:
        return []
