import copy
import json
import logging
from typing import Any

from mcp import ClientSession
from mcp.client.sse import sse_client

from backend.app.config import settings

logger = logging.getLogger(__name__)


class MCPClientBridge:
    """Bridges MCP server tools to OpenAI-compatible tool schemas and executes them."""

    def __init__(self, server_url: str | None = None) -> None:
        self.server_url = server_url or settings.MCP_SERVER_URL
        self._cached_tools: list[dict[str, Any]] = []
        self._tool_requires_user_id: set[str] = set()

    def _convert_mcp_tool_to_openai(self, tool: Any) -> dict[str, Any]:
        """Convert an MCP Tool definition to OpenAI function-calling schema.

        Strips `user_id` from the schema exposed to the LLM so the model cannot
        spoof another user's identity; the backend injects `user_id` securely.
        """
        schema = copy.deepcopy(tool.inputSchema or {"type": "object", "properties": {}})
        props = schema.get("properties", {})
        required = list(schema.get("required", []))

        if "user_id" in props:
            self._tool_requires_user_id.add(tool.name)
            del props["user_id"]
            if "user_id" in required:
                required.remove("user_id")

        schema["properties"] = props
        if required:
            schema["required"] = required
        elif "required" in schema:
            del schema["required"]

        return {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or f"Execute {tool.name}",
                "parameters": schema,
            },
        }

    async def get_openai_tools(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Fetch available tools from the MCP server and return OpenAI tool specs."""
        if self._cached_tools and not force_refresh:
            return self._cached_tools

        async with sse_client(self.server_url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                self._tool_requires_user_id.clear()
                self._cached_tools = [
                    self._convert_mcp_tool_to_openai(t) for t in result.tools
                ]
                logger.info("Loaded %d tools from MCP server.", len(self._cached_tools))
                return self._cached_tools

    async def call_tool(
        self, tool_name: str, arguments: dict[str, Any], user_id: str
    ) -> str:
        """Execute an MCP tool, injecting authenticated user_id when required."""
        # Ensure tools metadata is loaded so we know if user_id is needed
        if not self._cached_tools:
            await self.get_openai_tools()

        safe_args = dict(arguments or {})
        if tool_name in self._tool_requires_user_id:
            safe_args["user_id"] = user_id

        async with sse_client(self.server_url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments=safe_args)
                if not result.content:
                    return json.dumps({"status": "ok"})

                text_parts = []
                for block in result.content:
                    if hasattr(block, "text"):
                        text_parts.append(block.text)
                    else:
                        text_parts.append(str(block))
                return "\n".join(text_parts)


mcp_bridge = MCPClientBridge()
