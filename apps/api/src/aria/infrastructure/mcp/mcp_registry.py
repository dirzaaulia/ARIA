"""Config-driven MCP server registry implementing MCPPort."""

import json
import logging
from pathlib import Path
from typing import Any

from aria.infrastructure.mcp.mcp_client import MCPClientAdapter

logger = logging.getLogger("aria.mcp")


class MCPRegistry:
    """Loads stdio MCP server definitions and delegates tool calls via MCPClientAdapter."""

    def __init__(self, config_path: Path | str) -> None:
        self._config_path = Path(config_path)
        self._client = MCPClientAdapter()

    def _load_servers(self) -> dict[str, dict[str, Any]]:
        if not self._config_path.exists():
            return {}
        try:
            raw = json.loads(self._config_path.read_text(encoding="utf-8"))
            servers = raw.get("mcpServers", raw) if isinstance(raw, dict) else {}
            return {str(k): v for k, v in servers.items() if isinstance(v, dict) and v.get("command")}
        except Exception as exc:
            logger.warning("Failed to parse MCP config %s: %s", self._config_path, exc)
            return {}

    async def list_servers(self) -> list[dict[str, Any]]:
        servers = self._load_servers()
        return [
            {
                "name": name,
                "command": str(cfg["command"]),
                "args": [str(a) for a in cfg.get("args", [])],
                "enabled": bool(cfg.get("enabled", True)),
            }
            for name, cfg in servers.items()
        ]

    async def list_server_tools(self, server_name: str) -> list[dict[str, Any]]:
        cfg = self._load_servers().get(server_name)
        if not cfg or not cfg.get("enabled", True):
            return []
        return await self._client.list_tools(str(cfg["command"]), [str(a) for a in cfg.get("args", [])])

    async def call_server_tool(
        self, server_name: str, tool_name: str, arguments: dict[str, Any]
    ) -> Any:
        cfg = self._load_servers().get(server_name)
        if not cfg or not cfg.get("enabled", True):
            raise ValueError(f"MCP server '{server_name}' is not configured or disabled")
        return await self._client.call_tool(
            str(cfg["command"]), [str(a) for a in cfg.get("args", [])], tool_name, arguments
        )
