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

    @staticmethod
    def _require_success(operation: str, payload: Any) -> Any:
        if isinstance(payload, dict) and payload.get("success") is False:
            raise RuntimeError(f"DataHub MCP {operation} failed: {payload}")
        if isinstance(payload, str) and payload.lower().startswith("error"):
            raise RuntimeError(f"DataHub MCP {operation} failed: {payload}")
        return payload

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

    async def write_verification(
        self,
        *,
        title: str,
        content: str,
        target_urn: str,
        topics: list[str],
        quarantine_tag_urn: str | None,
    ) -> dict[str, Any]:
        """Apply the approved governance action and persist its evidence.

        VERIFIED selective-halt results receive the quarantine tag. Other
        results are recorded as documents without changing the asset's tags.
        Both operations share one MCP session to reduce Windows stdio churn.
        """
        if not self.settings.mutation_enabled:
            raise RuntimeError("MCP mutation tools are disabled")

        async with self.session() as session:
            tools = {tool.name for tool in (await session.list_tools()).tools}
            required = {"save_document"}
            if quarantine_tag_urn:
                required.add("add_tags")
            missing = required - tools
            if missing:
                raise RuntimeError(f"Missing DataHub MCP mutation tools: {sorted(missing)}")

            quarantine_result: Any = None
            if quarantine_tag_urn:
                raw_quarantine = await session.call_tool(
                    "add_tags",
                    {
                        "tag_urns": [quarantine_tag_urn],
                        "entity_urns": [target_urn],
                    },
                )
                quarantine_result = self._require_success(
                    "add_tags", self._content(raw_quarantine)
                )

            raw_document = await session.call_tool(
                "save_document",
                {
                    "document_type": "Analysis",
                    "title": title,
                    "content": content,
                    "topics": topics,
                    "related_assets": [target_urn],
                },
            )
            document_result = self._require_success(
                "save_document", self._content(raw_document)
            )
            return {
                "success": True,
                "quarantine_applied": quarantine_tag_urn is not None,
                "quarantine_tag_urn": quarantine_tag_urn,
                "quarantine": quarantine_result,
                "document": document_result,
            }
