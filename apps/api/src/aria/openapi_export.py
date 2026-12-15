"""Write the OpenAPI document the web client types are generated from.

Usage: uv run python -m aria.openapi_export <output.json>
"""

import json
import sys
import tempfile
from pathlib import Path

from aria.infrastructure.config.settings import Settings
from aria.presentation.main import create_app


def export_openapi(out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Settings(database_url=f"sqlite:///{(Path(tmp) / 'openapi.db').as_posix()}")
        schema = create_app(cfg).openapi()
    out.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    export_openapi(Path(sys.argv[1]))
