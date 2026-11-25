"""Official Model Context Protocol (MCP) client wrapper."""

from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClientAdapter:
    """Connects to local stdio MCP servers on demand without persistent coupling."""

    async def list_tools(self, command: str, args: list[str]) -> list[dict[str, Any]]:
        params = StdioServerParameters(command=command, args=args)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            res = await session.list_tools()
            return [{"name": t.name, "description": t.description or ""} for t in res.tools]

    async def call_tool(
        self, command: str, args: list[str], tool_name: str, arguments: dict[str, Any]
    ) -> Any:
        params = StdioServerParameters(command=command, args=args)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return await session.call_tool(tool_name, arguments=arguments)
