from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


Decision = Literal["HALT_AFFECTED_BRANCH", "MONITOR", "NO_ACTION"]


class IncidentScenario(BaseModel):
    key: str
    title: str
    description: str
    source_table: str
    condition_sql: str
    sample_columns: list[str]
    impact_fields: list[str]
    affected_branch: str
    unaffected_branch: str
    target_urn: str
    kill_surface: str


class SqlEvidence(BaseModel):
    axiom_id: str
    scenario_key: str
    total_rows: int
    affected_rows: int
    affected_rate: float
    sample_rows: list[dict[str, Any]]
    query: str
    source: str
    observed_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class AgentFinding(BaseModel):
    agent: str
    verdict: str
    reasoning: list[str]
    confidence: float = Field(ge=0, le=1)
    challenges: list[str] = Field(default_factory=list)


class VerificationResult(BaseModel):
    axiom_id: str
    version: int = 1
    title: str
    status: Literal["VERIFIED", "REJECTED", "INCONCLUSIVE"]
    confidence: float = Field(ge=0, le=1)
    decision: Decision
    affected_asset: str
    protected_asset: str
    falsification_condition: str
    provenance: list[str]
    investigator: AgentFinding
    skeptic: AgentFinding
    arbiter: AgentFinding
    mcp_context: dict[str, Any]
    sql_evidence: SqlEvidence
