"""Unit tests for tree-sitter AST symbol extraction & OpenTelemetry span IDs."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria.application.context.ast_mapper import extract_ast_symbols
from aria.infrastructure.telemetry.otel_postgres import OTelPostgresRecorder


def test_ast_mapper_extracts_python_and_ts_symbols(tmp_path: Path) -> None:
    py_file = tmp_path / "sample.py"
    py_file.write_text("class Engine:\n    def run(self) -> None:\n        pass\n", encoding="utf-8")
    py_syms = extract_ast_symbols(py_file)
    assert any("Engine" in s for s in py_syms)
    assert any("run" in s for s in py_syms)

    ts_file = tmp_path / "sample.ts"
    ts_file.write_text(
        "export interface Config { ok: boolean }\nexport function boot() { return true; }\n",
        encoding="utf-8",
    )
    ts_syms = extract_ast_symbols(ts_file)
    assert any("Config" in s for s in ts_syms)
    assert any("boot" in s for s in ts_syms)


@pytest.mark.asyncio
async def test_otel_recorder_attaches_real_trace_and_span_ids() -> None:
    added: list[object] = []
    session = MagicMock()
    session.add = added.append
    session.commit = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)

    recorder = OTelPostgresRecorder(session_factory=lambda: session)  # type: ignore[arg-type]
    await recorder.record_span("msn-1", "graph.plan", {"mode": "mission"}, 12.5)

    assert len(added) == 1
    model = added[0]
    otel_meta = model.attributes["_otel"]  # type: ignore[attr-defined]
    assert len(otel_meta["trace_id"]) == 32
    assert len(otel_meta["span_id"]) == 16
