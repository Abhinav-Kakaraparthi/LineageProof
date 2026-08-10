from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

import lineageproof.airflow_gate as gate
from lineageproof.config import Settings


QUARANTINE_TAG = "urn:li:tag:LineageProofQuarantined"
BILLING_URN = (
    "urn:li:dataset:(urn:li:dataPlatform:sqlite,healthcare.main.mart_billing,PROD)"
)
DEMOGRAPHICS_URN = (
    "urn:li:dataset:(urn:li:dataPlatform:sqlite,healthcare.main.mart_demographics,PROD)"
)


def settings() -> Settings:
    return Settings(
        datahub_gms_token="test-token",
        quarantine_tag_urn=QUARANTINE_TAG,
    )


class FakeGraph:
    def __init__(
        self,
        tags_by_urn: dict[str, list[str]],
        *,
        error: Exception | None = None,
    ) -> None:
        self.tags_by_urn = tags_by_urn
        self.error = error
        self.closed = False

    def get_tags(self, asset_urn: str) -> Any:
        if self.error:
            raise self.error
        tags = [SimpleNamespace(tag=value) for value in self.tags_by_urn.get(asset_urn, [])]
        return SimpleNamespace(tags=tags) if tags else None

    def close(self) -> None:
        self.closed = True


def factory_for(graph: FakeGraph):
    return lambda _: graph


def test_available_asset_passes_and_connection_closes():
    graph = FakeGraph({DEMOGRAPHICS_URN: []})

    decision = gate.require_asset_available(
        DEMOGRAPHICS_URN,
        settings=settings(),
        graph_factory=factory_for(graph),
    )

    assert not decision.quarantined
    assert decision.observed_tag_urns == ()
    assert graph.closed


def test_quarantined_asset_is_blocked():
    graph = FakeGraph({BILLING_URN: [QUARANTINE_TAG]})

    with pytest.raises(gate.AssetQuarantinedError, match="Blocked"):
        gate.require_asset_available(
            BILLING_URN,
            settings=settings(),
            graph_factory=factory_for(graph),
        )

    assert graph.closed


def test_unavailable_datahub_fails_closed():
    graph = FakeGraph({}, error=ConnectionError("GMS unavailable"))

    with pytest.raises(gate.QuarantineCheckError, match="Could not verify"):
        gate.read_quarantine_state(
            BILLING_URN,
            settings=settings(),
            graph_factory=factory_for(graph),
        )

    assert graph.closed


def test_missing_token_fails_before_connecting():
    called = False

    def factory(_: Settings) -> FakeGraph:
        nonlocal called
        called = True
        return FakeGraph({})

    with pytest.raises(gate.QuarantineCheckError, match="DATAHUB_GMS_TOKEN"):
        gate.read_quarantine_state(
            BILLING_URN,
            settings=Settings(datahub_gms_token=""),
            graph_factory=factory,
        )

    assert not called


def test_airflow_callable_raises_airflow_exception_for_quarantine(monkeypatch):
    class FakeAirflowException(Exception):
        pass

    monkeypatch.setattr(gate, "_airflow_exception", FakeAirflowException)
    graph = FakeGraph({BILLING_URN: [QUARANTINE_TAG]})

    with pytest.raises(FakeAirflowException, match="Blocked"):
        gate.airflow_quarantine_gate(
            BILLING_URN,
            settings=settings(),
            graph_factory=factory_for(graph),
        )


def test_airflow_callable_fails_closed_when_datahub_is_unavailable(monkeypatch):
    class FakeAirflowException(Exception):
        pass

    monkeypatch.setattr(gate, "_airflow_exception", FakeAirflowException)
    graph = FakeGraph({}, error=ConnectionError("GMS unavailable"))

    with pytest.raises(FakeAirflowException, match="Could not verify"):
        gate.airflow_quarantine_gate(
            DEMOGRAPHICS_URN,
            settings=settings(),
            graph_factory=factory_for(graph),
        )


def test_airflow_callable_returns_serializable_allowed_decision():
    graph = FakeGraph({DEMOGRAPHICS_URN: []})

    result = gate.airflow_quarantine_gate(
        DEMOGRAPHICS_URN,
        settings=settings(),
        graph_factory=factory_for(graph),
    )

    assert result["asset_urn"] == DEMOGRAPHICS_URN
    assert result["quarantined"] is False
    assert result["observed_tag_urns"] == ()


def test_two_branches_are_enforced_independently():
    graph = FakeGraph(
        {
            BILLING_URN: [QUARANTINE_TAG],
            DEMOGRAPHICS_URN: [],
        }
    )

    with pytest.raises(gate.AssetQuarantinedError):
        gate.require_asset_available(
            BILLING_URN,
            settings=settings(),
            graph_factory=factory_for(graph),
        )

    decision = gate.require_asset_available(
        DEMOGRAPHICS_URN,
        settings=settings(),
        graph_factory=factory_for(graph),
    )
    assert not decision.quarantined
