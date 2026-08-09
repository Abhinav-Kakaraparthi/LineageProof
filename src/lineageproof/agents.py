from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from .models import AgentFinding, IncidentScenario, SqlEvidence
from .ollama_client import OllamaClient


RESPONSE_SHAPE = {
    "verdict": "the exact verdict requested in the instructions",
    "reasoning": ["exactly 3 short, evidence-grounded reasons"],
    "confidence": 0.0,
    "challenges": ["one concrete falsification test"],
}


def _parse_finding(
    agent: str, payload: dict[str, Any], fallback: AgentFinding
) -> AgentFinding:
    try:
        return AgentFinding(
            agent=agent,
            verdict=str(payload.get("verdict", fallback.verdict)),
            reasoning=[str(item) for item in payload.get("reasoning", [])]
            or fallback.reasoning,
            confidence=max(0.0, min(1.0, float(payload.get("confidence", 0.5)))),
            challenges=[str(item) for item in payload.get("challenges", [])],
        )
    except (TypeError, ValueError, ValidationError):
        return fallback


def _dataset_names(value: Any) -> list[str]:
    """Extract dataset names from MCP payloads without feeding huge JSON to the LLM."""
    text = json.dumps(value, default=str)
    names = re.findall(r"healthcare\.main\.([A-Za-z0-9_]+),PROD", text)
    return sorted(set(names))


def _schema_field_names(value: Any) -> list[str]:
    """Extract DataHub fieldPath values from parsed or text MCP responses."""
    fields: set[str] = set()

    def visit(item: Any) -> None:
        if isinstance(item, dict):
            for key, child in item.items():
                if key in {"fieldPath", "field_path"} and isinstance(child, str):
                    fields.add(child)
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)
        elif isinstance(item, str):
            fields.update(
                re.findall(r'"(?:fieldPath|field_path)"\s*:\s*"([^"]+)"', item)
            )

    visit(value)
    return sorted(fields)


def schema_scope_proven(
    scenario: IncidentScenario, mcp_context: dict[str, Any]
) -> bool:
    target_fields = set(_schema_field_names(mcp_context.get("target_schema", {})))
    protected_fields = set(
        _schema_field_names(mcp_context.get("protected_schema", {}))
    )
    return bool(target_fields) and all(
        field in target_fields and field not in protected_fields
        for field in scenario.impact_fields
    )


def _scope_reason(
    scenario: IncidentScenario, mcp_context: dict[str, Any]
) -> str:
    fields = ", ".join(f"`{field}`" for field in scenario.impact_fields)
    if schema_scope_proven(scenario, mcp_context):
        return (
            f"DataHub MCP schemas show {fields} in {scenario.affected_branch} but not "
            f"in {scenario.unaffected_branch}, proving the narrower impact boundary."
        )
    return (
        f"DataHub MCP schemas do not prove that {fields} is exclusive to "
        f"{scenario.affected_branch}; selective halting is therefore not justified."
    )


def _is_grounded(
    finding: AgentFinding,
    *,
    verdict: str,
    required_terms: list[str],
) -> bool:
    """Reject generic model prose that does not address the actual incident."""
    text = " ".join(
        [finding.verdict, *finding.reasoning, *finding.challenges]
    ).lower().replace(",", "")
    return (
        finding.verdict.upper() == verdict
        and len(finding.reasoning) >= 2
        and bool(finding.challenges)
        and all(term.lower().replace(",", "") in text for term in required_terms)
    )


def _context_text(
    scenario: IncidentScenario, evidence: SqlEvidence, mcp_context: dict[str, Any]
) -> str:
    entity_names = _dataset_names(mcp_context.get("entity", {}))
    lineage_names = _dataset_names(mcp_context.get("lineage", {}))
    target_fields = _schema_field_names(mcp_context.get("target_schema", {}))
    protected_fields = _schema_field_names(mcp_context.get("protected_schema", {}))
    return f"""
Incident: {scenario.title}
Meaning: {scenario.description}

Deterministic read-only SQL evidence:
- Query: {evidence.query}
- Result: {evidence.affected_rows:,} violations out of {evidence.total_rows:,} rows ({evidence.affected_rate:.2%})
- Sample violations: {json.dumps(evidence.sample_rows[:3], default=str)}

DataHub MCP evidence:
- Transport: {mcp_context.get('transport', 'unknown')}
- Target URN: {scenario.target_urn}
- Entity datasets returned: {', '.join(entity_names) or 'none'}
- Upstream lineage datasets returned: {', '.join(lineage_names) or 'none'}
- Proposed affected branch: {scenario.affected_branch}
- Proposed protected sibling branch: {scenario.unaffected_branch}
- Incident impact fields: {', '.join(scenario.impact_fields)}
- Affected branch schema fields: {', '.join(target_fields) or 'none'}
- Protected branch schema fields: {', '.join(protected_fields) or 'none'}

Falsification condition: {scenario.kill_surface}

Do not summarize the catalog generally. Analyze this incident only. Distinguish
direct SQL proof from DataHub lineage proof. Never claim that missing health
metadata invalidates a directly measured SQL violation.

Return only JSON matching this shape:
{json.dumps(RESPONSE_SHAPE)}
""".strip()


def run_investigator(
    client: OllamaClient,
    scenario: IncidentScenario,
    evidence: SqlEvidence,
    mcp_context: dict[str, Any],
) -> AgentFinding:
    fallback = AgentFinding(
        agent="Investigator",
        verdict="INCIDENT_CONFIRMED" if evidence.affected_rows else "NO_INCIDENT",
        reasoning=[
            f"The read-only SQL check found {evidence.affected_rows:,} violations across {evidence.total_rows:,} source rows.",
            f"DataHub MCP lineage connects {scenario.source_table} through staging to {scenario.affected_branch}.",
            _scope_reason(scenario, mcp_context),
        ],
        confidence=0.92 if evidence.affected_rows else 0.95,
        challenges=[scenario.kill_surface],
    )
    try:
        payload = client.generate_json(
            "You are the Investigator in an adversarial data incident review. Return "
            "verdict INCIDENT_CONFIRMED when measured violations exist, otherwise "
            "NO_INCIDENT. Build the strongest causal case. Your three reasons must "
            "cover the exact row count, MCP lineage into the affected branch, and why "
            "the sibling branch can remain available. Never invent entities.",
            _context_text(scenario, evidence, mcp_context),
        )
        finding = _parse_finding("Investigator", payload, fallback)
        expected = "INCIDENT_CONFIRMED" if evidence.affected_rows else "NO_INCIDENT"
        if not _is_grounded(
            finding,
            verdict=expected,
            required_terms=[
                str(evidence.affected_rows),
                scenario.affected_branch,
                scenario.unaffected_branch,
            ],
        ):
            return fallback
        finding.reasoning = [*finding.reasoning[:2], _scope_reason(scenario, mcp_context)]
        finding.challenges = [scenario.kill_surface]
        return finding
    except Exception:
        return fallback


def run_skeptic(
    client: OllamaClient,
    scenario: IncidentScenario,
    evidence: SqlEvidence,
    mcp_context: dict[str, Any],
) -> AgentFinding:
    scope_proven = schema_scope_proven(scenario, mcp_context)
    fallback = AgentFinding(
        agent="Skeptic",
        verdict=(
            "CLAIM_SURVIVES_CHALLENGE"
            if evidence.affected_rows and scope_proven
            else "SCOPE_NOT_PROVEN"
        ),
        reasoning=[
            f"Documentation estimates are not proof, but the live SQL result independently confirms {evidence.affected_rows:,} violations.",
            _scope_reason(scenario, mcp_context),
            (
                f"The proposed halt is narrow: isolate {scenario.affected_branch} and keep {scenario.unaffected_branch} running."
                if scope_proven
                else "A selective halt must be rejected until the branch boundary is proven."
            ),
        ],
        confidence=0.86 if evidence.affected_rows else 0.96,
        challenges=[
            scenario.kill_surface,
            "Re-run the same deterministic SQL check after remediation.",
        ],
    )
    try:
        prompt = _context_text(scenario, evidence, mcp_context)
        payload = client.generate_json(
            "You are the Skeptic in an adversarial data incident review. Try to reject "
            "the incident by challenging approximate documentation, SQL validity, "
            "lineage scope, and over-broad shutdown risk. If exact SQL and MCP lineage "
            "survive, return verdict CLAIM_SURVIVES_CHALLENGE; if schema scope does not "
            "survive, return SCOPE_NOT_PROVEN. Your reasons must cite the exact row "
            "count and compare the affected and protected branches.",
            prompt,
        )
        finding = _parse_finding("Skeptic", payload, fallback)
        expected = (
            "CLAIM_SURVIVES_CHALLENGE"
            if evidence.affected_rows and scope_proven
            else "SCOPE_NOT_PROVEN"
        )
        if not _is_grounded(
            finding,
            verdict=expected,
            required_terms=[
                str(evidence.affected_rows),
                scenario.affected_branch,
                scenario.unaffected_branch,
            ],
        ):
            return fallback
        finding.reasoning = [
            finding.reasoning[0],
            _scope_reason(scenario, mcp_context),
            fallback.reasoning[2],
        ]
        finding.challenges = fallback.challenges
        return finding
    except Exception:
        return fallback


def run_arbiter(
    client: OllamaClient,
    scenario: IncidentScenario,
    evidence: SqlEvidence,
    mcp_context: dict[str, Any],
    investigator: AgentFinding,
    skeptic: AgentFinding,
) -> AgentFinding:
    scope_proven = schema_scope_proven(scenario, mcp_context)
    fallback = AgentFinding(
        agent="Arbiter",
        verdict="SELECTIVE_HALT" if evidence.affected_rows and scope_proven else "NO_ACTION",
        reasoning=[
            f"The exact SQL result verifies {evidence.affected_rows:,} violations with a declared falsification test.",
            f"DataHub MCP establishes the impact path into {scenario.affected_branch}.",
            (
                f"Halt only {scenario.affected_branch}; DataHub schema evidence keeps {scenario.unaffected_branch} outside this issue's kill surface."
                if scope_proven
                else "Take no automated action because DataHub schema evidence does not isolate the impact to one branch."
            ),
        ],
        confidence=0.9 if evidence.affected_rows else 0.96,
        challenges=[scenario.kill_surface],
    )
    prompt = _context_text(scenario, evidence, mcp_context)
    prompt += (
        "\n\nInvestigator:\n"
        + investigator.model_dump_json(indent=2)
        + "\n\nSkeptic:\n"
        + skeptic.model_dump_json(indent=2)
    )
    try:
        payload = client.generate_json(
            "You are the Arbiter. Reconcile the Investigator and Skeptic using the "
            "evidence, not consensus. Return SELECTIVE_HALT only when the SQL violation "
            "and MCP impact path survive challenge; otherwise return NO_ACTION. State "
            "exactly what halts, what stays running, and the falsification test. Prefer "
            "the narrowest reversible decision.",
            prompt,
        )
        finding = _parse_finding("Arbiter", payload, fallback)
        expected = "SELECTIVE_HALT" if evidence.affected_rows and scope_proven else "NO_ACTION"
        if not _is_grounded(
            finding,
            verdict=expected,
            required_terms=[
                str(evidence.affected_rows),
                scenario.affected_branch,
                scenario.unaffected_branch,
            ],
        ):
            return fallback
        finding.reasoning = fallback.reasoning
        finding.challenges = [scenario.kill_surface]
        return finding
    except Exception:
        return fallback
