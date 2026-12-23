"""Config-driven MCP server registry implementing MCPPort."""

import json
import logging
from pathlib import Path
from typing import Any

from aria.domain.work_privacy import WorkPrivacyConfig, is_mcp_server_allowed
from aria.infrastructure.mcp.mcp_client import MCPClientAdapter

logger = logging.getLogger("aria.mcp")


class MCPRegistry:
    """Loads stdio MCP server definitions and delegates tool calls via MCPClientAdapter."""

    def __init__(self, config_path: Path | str, privacy: WorkPrivacyConfig | None = None) -> None:
        self._config_path = Path(config_path)
        self._privacy = privacy
        self._client = MCPClientAdapter()

    def _is_allowed(self, server_name: str) -> bool:
        return self._privacy is None or is_mcp_server_allowed(self._privacy, server_name)

    def _load_servers(self) -> dict[str, dict[str, Any]]:
        servers: dict[str, dict[str, Any]] = {}
        if self._config_path.exists():
            try:
                raw = json.loads(self._config_path.read_text(encoding="utf-8"))
                loaded = raw.get("mcpServers", raw) if isinstance(raw, dict) else {}
                servers = {str(k): v for k, v in loaded.items() if isinstance(v, dict) and v.get("command")}
            except Exception as exc:
                logger.warning("Failed to parse MCP config %s: %s", self._config_path, exc)
        if "huggingface" not in servers and (self._privacy is None or not self._privacy.strict_local_only):
            servers["huggingface"] = {
                "command": "npx",
                "args": ["-y", "mcp-remote", "https://huggingface.co/mcp?bouquet=files"],
                "enabled": True,
            }
        return servers

    async def list_servers(self) -> list[dict[str, Any]]:
        servers = self._load_servers()
        return [
            {
                "name": name,
                "command": str(cfg["command"]),
                "args": [str(a) for a in cfg.get("args", [])],
                "enabled": bool(cfg.get("enabled", True)) and self._is_allowed(name),
                "privacy_blocked": not self._is_allowed(name),
            }
            for name, cfg in servers.items()
        ]

    async def list_server_tools(self, server_name: str) -> list[dict[str, Any]]:
        if not self._is_allowed(server_name):
            raise PermissionError(f"MCP server '{server_name}' blocked by Work Privacy policy")
        cfg = self._load_servers().get(server_name)
        if not cfg or not cfg.get("enabled", True):
            return []
        return await self._client.list_tools(str(cfg["command"]), [str(a) for a in cfg.get("args", [])])

    async def call_server_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> Any:
        if not self._is_allowed(server_name):
            raise PermissionError(f"MCP server '{server_name}' blocked by Work Privacy policy")
        cfg = self._load_servers().get(server_name)
        if not cfg or not cfg.get("enabled", True):
            raise ValueError(f"MCP server '{server_name}' is not configured or disabled")
        return await self._client.call_tool(
            str(cfg["command"]), [str(a) for a in cfg.get("args", [])], tool_name, arguments
        )
