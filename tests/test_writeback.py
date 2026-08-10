from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

import lineageproof.orchestrator as orchestrator
from lineageproof.config import Settings
from lineageproof.mcp_client import DataHubMCPClient


def result_stub(*, verified: bool) -> Any:
    return SimpleNamespace(
        axiom_id="LP-TEST-001",
        title="Test incident",
        status="VERIFIED" if verified else "INCONCLUSIVE",
        decision="HALT_AFFECTED_BRANCH" if verified else "NO_ACTION",
        affected_asset="mart_billing",
        protected_asset="mart_demographics",
        sql_evidence=SimpleNamespace(
            scenario_key="negative_billing",
            affected_rows=10,
        ),
    )


def test_verified_result_is_allowed_to_quarantine():
    assert orchestrator.quarantine_allowed(result_stub(verified=True))


def test_inconclusive_result_cannot_quarantine():
    assert not orchestrator.quarantine_allowed(result_stub(verified=False))


def test_writeback_only_tags_verified_results(monkeypatch):
    calls: list[dict[str, Any]] = []

    class FakeClient:
        def __init__(self, settings: Settings) -> None:
            self.settings = settings

        async def write_verification(self, **kwargs: Any) -> dict[str, Any]:
            calls.append(kwargs)
            return {"success": True}

    monkeypatch.setattr(orchestrator, "DataHubMCPClient", FakeClient)
    monkeypatch.setattr(orchestrator, "verification_markdown", lambda result: "report")
    settings = Settings(
        datahub_gms_token="test-token",
        quarantine_tag_urn="urn:li:tag:LineageProofQuarantined",
    )

    asyncio.run(orchestrator.writeback(result_stub(verified=True), settings))
    asyncio.run(orchestrator.writeback(result_stub(verified=False), settings))

    assert calls[0]["quarantine_tag_urn"] == settings.quarantine_tag_urn
    assert calls[1]["quarantine_tag_urn"] is None


def test_mcp_error_payload_is_rejected():
    with pytest.raises(RuntimeError, match="add_tags failed"):
        DataHubMCPClient._require_success(
            "add_tags",
            "Error calling tool 'add_tags': tag does not exist",
        )
