from __future__ import annotations

import asyncio
import json
from typing import Any

from .agents import run_arbiter, run_investigator, run_skeptic, schema_scope_proven
from .config import Settings
from .mcp_client import DataHubMCPClient
from .models import VerificationResult
from .ollama_client import OllamaClient
from .scenarios import SCENARIOS
from .sql_evidence import collect_sql_evidence


def _contains_context(context: dict[str, Any], value: str) -> bool:
    return value.lower() in json.dumps(context, default=str).lower()


def calculate_confidence(
    *,
    affected_rows: int,
    target_urn: str,
    affected_branch: str,
    mcp_context: dict[str, Any],
    investigator_confidence: float,
    skeptic_confidence: float,
    scope_proven: bool,
) -> float:
    evidence_score = 1.0 if affected_rows > 0 else 0.0
    lineage_score = 1.0 if _contains_context(mcp_context, affected_branch) else 0.0
    metadata_score = 1.0 if _contains_context(mcp_context, target_urn) else 0.0
    agent_score = (investigator_confidence + skeptic_confidence) / 2
    score = (
        0.35 * evidence_score
        + 0.20 * lineage_score
        + 0.10 * metadata_score
        + 0.15 * float(scope_proven)
        + 0.20 * agent_score
    )
    return round(max(0.0, min(1.0, score)), 3)


def quarantine_allowed(result: VerificationResult) -> bool:
    return (
        result.status == "VERIFIED"
        and result.decision == "HALT_AFFECTED_BRANCH"
        and result.sql_evidence.affected_rows > 0
    )


async def investigate(scenario_key: str, settings: Settings) -> VerificationResult:
    scenario = SCENARIOS[scenario_key]
    evidence = collect_sql_evidence(settings.healthcare_db_path, scenario)
    mcp = DataHubMCPClient(settings)
    protected_urn = scenario.target_urn.replace(
        scenario.affected_branch, scenario.unaffected_branch
    )
    mcp_context = await mcp.collect_context(scenario.target_urn, protected_urn)
    ollama = OllamaClient(settings.ollama_url, settings.ollama_model)

    investigator = await asyncio.to_thread(
        run_investigator, ollama, scenario, evidence, mcp_context
    )
    skeptic = await asyncio.to_thread(
        run_skeptic, ollama, scenario, evidence, mcp_context
    )
    arbiter = await asyncio.to_thread(
        run_arbiter,
        ollama,
        scenario,
        evidence,
        mcp_context,
        investigator,
        skeptic,
    )

    scope_proven = schema_scope_proven(scenario, mcp_context)
    confidence = calculate_confidence(
        affected_rows=evidence.affected_rows,
        target_urn=scenario.target_urn,
        affected_branch=scenario.affected_branch,
        mcp_context=mcp_context,
        investigator_confidence=investigator.confidence,
        skeptic_confidence=skeptic.confidence,
        scope_proven=scope_proven,
    )
    verified = evidence.affected_rows > 0 and confidence >= 0.75 and scope_proven
    return VerificationResult(
        axiom_id=evidence.axiom_id,
        title=scenario.title,
        status="VERIFIED" if verified else ("REJECTED" if not evidence.affected_rows else "INCONCLUSIVE"),
        confidence=confidence,
        decision="HALT_AFFECTED_BRANCH" if verified else "NO_ACTION",
        affected_asset=scenario.affected_branch,
        protected_asset=scenario.unaffected_branch,
        falsification_condition=scenario.kill_surface,
        provenance=[
            f"SQLite read-only query: {evidence.query}",
            f"DataHub MCP entity: {scenario.target_urn}",
            "DataHub MCP upstream lineage (max 3 hops)",
            "DataHub MCP schema comparison for affected and protected branches",
        ],
        investigator=investigator,
        skeptic=skeptic,
        arbiter=arbiter,
        mcp_context=mcp_context,
        sql_evidence=evidence,
    )


def verification_markdown(result: VerificationResult) -> str:
    evidence = result.sql_evidence
    if quarantine_allowed(result):
        approved_action = (
            f"Apply the DataHub quarantine tag to `{result.affected_asset}` and preserve "
            f"`{result.protected_asset}`. The tag is a machine-readable governance signal; "
            "source rows remain read-only."
        )
    else:
        approved_action = (
            "Persist this investigation as context only. Do not apply a quarantine tag "
            "because the selective impact boundary was not proven."
        )

    return f"""# {result.axiom_id}: {result.title}

**Status:** {result.status}
**Confidence:** {result.confidence:.1%}
**Decision:** {result.decision}

## Verified evidence

- Affected rows: **{evidence.affected_rows:,} / {evidence.total_rows:,}** ({evidence.affected_rate:.2%})
- Affected branch: `{result.affected_asset}`
- Protected branch: `{result.protected_asset}`
- SQL check: `{evidence.query}`

## Approved DataHub action

{approved_action}

## Kill surface

{result.falsification_condition}

## Adversarial collision

### Investigator
{chr(10).join(f'- {item}' for item in result.investigator.reasoning)}

### Skeptic
{chr(10).join(f'- {item}' for item in result.skeptic.reasoning)}

### Arbiter
{chr(10).join(f'- {item}' for item in result.arbiter.reasoning)}

## Provenance
{chr(10).join(f'- {item}' for item in result.provenance)}

_Prepared by LineageProof for explicit human-approved DataHub writeback._
"""


async def writeback(result: VerificationResult, settings: Settings) -> Any:
    scenario = SCENARIOS[result.sql_evidence.scenario_key]
    client = DataHubMCPClient(settings)
    tag_urn = settings.quarantine_tag_urn if quarantine_allowed(result) else None
    return await client.write_verification(
        title=f"{result.axiom_id}: {result.title}",
        content=verification_markdown(result),
        target_urn=scenario.target_urn,
        topics=["lineageproof", "data-quality", result.status.lower()],
        quarantine_tag_urn=tag_urn,
    )
