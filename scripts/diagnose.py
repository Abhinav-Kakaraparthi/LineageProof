from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lineageproof.config import Settings  # noqa: E402
from lineageproof.agents import _schema_field_names, schema_scope_proven  # noqa: E402
from lineageproof.mcp_client import DataHubMCPClient  # noqa: E402
from lineageproof.ollama_client import OllamaClient  # noqa: E402
from lineageproof.scenarios import SCENARIOS  # noqa: E402
from lineageproof.sql_evidence import collect_sql_evidence  # noqa: E402


async def main() -> None:
    settings = Settings()
    errors = settings.validate()
    if errors:
        raise SystemExit("\n".join(errors))

    scenario = SCENARIOS["negative_billing"]
    evidence = collect_sql_evidence(settings.healthcare_db_path, scenario)
    print(f"SQLite evidence: {evidence.affected_rows:,} affected rows")
    print(
        "Ollama: "
        + (
            "ready"
            if OllamaClient(settings.ollama_url, settings.ollama_model).health()
            else "unavailable"
        )
    )
    protected_urn = scenario.target_urn.replace(
        scenario.affected_branch, scenario.unaffected_branch
    )
    context = await DataHubMCPClient(settings).collect_context(
        scenario.target_urn, protected_urn
    )
    print(f"MCP transport: {context['transport']}")
    print(f"MCP tools: {len(context['available_tools'])}")
    required_actions = {"add_tags", "save_document"}
    missing_actions = required_actions - set(context["available_tools"])
    if missing_actions:
        raise SystemExit(f"Missing MCP action tools: {sorted(missing_actions)}")
    print("MCP action tools: add_tags, save_document")
    print(
        "Affected schema fields: "
        + ", ".join(_schema_field_names(context["target_schema"]))
    )
    print(
        "Protected schema fields: "
        + ", ".join(_schema_field_names(context["protected_schema"]))
    )
    print(
        "Selective scope: "
        + ("proven" if schema_scope_proven(scenario, context) else "not proven")
    )
    print("Diagnosis passed")


if __name__ == "__main__":
    asyncio.run(main())
