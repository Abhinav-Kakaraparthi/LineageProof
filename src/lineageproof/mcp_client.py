from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .config import Settings


class DataHubMCPClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _server_parameters(self) -> StdioServerParameters:
        env = dict(os.environ)
        env.update(
            {
                "DATAHUB_GMS_URL": self.settings.datahub_gms_url,
                "DATAHUB_GMS_TOKEN": self.settings.datahub_gms_token,
                "TOOLS_IS_MUTATION_ENABLED": str(
                    self.settings.mutation_enabled
                ).lower(),
                "SAVE_DOCUMENT_TOOL_ENABLED": "true",
            }
        )
        return StdioServerParameters(
            command=self.settings.mcp_command,
            args=[self.settings.mcp_package],
            env=env,
        )

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ClientSession]:
        async with stdio_client(self._server_parameters()) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

    @staticmethod
    def _content(result: Any) -> Any:
        blocks: list[Any] = []
        for block in result.content:
            if hasattr(block, "text"):
                text = block.text
                try:
                    blocks.append(json.loads(text))
                except (json.JSONDecodeError, TypeError):
                    blocks.append(text)
            elif hasattr(block, "model_dump"):
                blocks.append(block.model_dump())
            else:
                blocks.append(str(block))
        return blocks[0] if len(blocks) == 1 else blocks

    async def collect_context(
        self, target_urn: str, protected_urn: str
    ) -> dict[str, Any]:
        async with self.session() as session:
            tools = {tool.name for tool in (await session.list_tools()).tools}
            required = {"search", "get_entities", "get_lineage", "list_schema_fields"}
            missing = required - tools
            if missing:
                raise RuntimeError(f"Missing DataHub MCP tools: {sorted(missing)}")

            search = await session.call_tool(
                "search", {"query": "/q healthcare", "num_results": 10}
            )
            entity = await session.call_tool("get_entities", {"urns": target_urn})
            lineage = await session.call_tool(
                "get_lineage",
                {"urn": target_urn, "upstream": True, "max_hops": 3},
            )
            target_schema = await session.call_tool(
                "list_schema_fields", {"urn": target_urn}
            )
            protected_schema = await session.call_tool(
                "list_schema_fields", {"urn": protected_urn}
            )
            return {
                "transport": "MCP/stdio",
                "target_urn": target_urn,
                "search": self._content(search),
                "entity": self._content(entity),
                "lineage": self._content(lineage),
                "target_schema": self._content(target_schema),
                "protected_urn": protected_urn,
                "protected_schema": self._content(protected_schema),
                "available_tools": sorted(tools),
            }

    async def save_verification_document(
        self,
        *,
        title: str,
        content: str,
        target_urn: str,
        topics: list[str],
    ) -> Any:
        if not self.settings.mutation_enabled:
            raise RuntimeError("MCP mutation tools are disabled")
        async with self.session() as session:
            tools = {tool.name for tool in (await session.list_tools()).tools}
            if "save_document" not in tools:
                raise RuntimeError("save_document is not available from the MCP server")
            result = await session.call_tool(
                "save_document",
                {
                    "document_type": "Analysis",
                    "title": title,
                    "content": content,
                    "topics": topics,
                    "related_assets": [target_urn],
                },
            )
            return self._content(result)
