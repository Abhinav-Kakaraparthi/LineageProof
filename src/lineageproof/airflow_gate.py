from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Callable

from .config import Settings


GraphFactory = Callable[[Settings], Any]


class QuarantineCheckError(RuntimeError):
    """Raised when DataHub cannot provide a trustworthy quarantine state."""


class AssetQuarantinedError(RuntimeError):
    """Raised when an asset has the LineageProof quarantine tag."""


@dataclass(frozen=True)
class GateDecision:
    asset_urn: str
    quarantine_tag_urn: str
    observed_tag_urns: tuple[str, ...]
    quarantined: bool

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _default_graph_factory(settings: Settings) -> Any:
    # Imported lazily so unit tests and the local package do not require Airflow.
    from datahub.ingestion.graph.client import DataHubGraph, DatahubClientConfig

    return DataHubGraph(
        DatahubClientConfig(
            server=settings.datahub_gms_url,
            token=settings.datahub_gms_token,
            timeout_sec=10,
        )
    )


def _close_graph(graph: Any) -> None:
    close = getattr(graph, "close", None)
    if callable(close):
        close()


def read_quarantine_state(
    asset_urn: str,
    *,
    settings: Settings | None = None,
    graph_factory: GraphFactory | None = None,
) -> GateDecision:
    """Read an asset's current DataHub tags and return the gate decision.

    This function performs no mutation. A failed lookup raises
    QuarantineCheckError so callers can fail closed instead of silently running.
    """
    resolved_settings = settings or Settings()
    if not resolved_settings.datahub_gms_token:
        raise QuarantineCheckError("DATAHUB_GMS_TOKEN is required by the Airflow gate")

    factory = graph_factory or _default_graph_factory
    graph: Any | None = None
    try:
        graph = factory(resolved_settings)
        global_tags = graph.get_tags(asset_urn)
        observed = tuple(
            sorted(
                str(association.tag)
                for association in (global_tags.tags if global_tags else [])
            )
        )
    except Exception as exc:
        raise QuarantineCheckError(
            f"Could not verify DataHub quarantine state for {asset_urn}: {exc}"
        ) from exc
    finally:
        if graph is not None:
            _close_graph(graph)

    quarantine_tag = resolved_settings.quarantine_tag_urn
    return GateDecision(
        asset_urn=asset_urn,
        quarantine_tag_urn=quarantine_tag,
        observed_tag_urns=observed,
        quarantined=quarantine_tag in observed,
    )


def require_asset_available(
    asset_urn: str,
    *,
    settings: Settings | None = None,
    graph_factory: GraphFactory | None = None,
) -> GateDecision:
    """Return the decision when safe; raise when the asset is quarantined."""
    decision = read_quarantine_state(
        asset_urn,
        settings=settings,
        graph_factory=graph_factory,
    )
    if decision.quarantined:
        raise AssetQuarantinedError(
            f"Blocked {asset_urn}: DataHub tag {decision.quarantine_tag_urn} is present"
        )
    return decision


def _airflow_exception(message: str) -> Exception:
    try:
        from airflow.exceptions import AirflowException
    except ImportError as exc:
        raise RuntimeError(
            "airflow_quarantine_gate must run inside an Apache Airflow environment"
        ) from exc
    return AirflowException(message)


def airflow_quarantine_gate(
    asset_urn: str,
    *,
    settings: Settings | None = None,
    graph_factory: GraphFactory | None = None,
) -> dict[str, Any]:
    """Airflow Python task callable that blocks quarantined DataHub assets.

    Both an explicit quarantine and an unavailable DataHub check become an
    AirflowException. This fail-closed behavior prevents a metadata outage from
    accidentally bypassing an active quarantine.
    """
    try:
        decision = require_asset_available(
            asset_urn,
            settings=settings,
            graph_factory=graph_factory,
        )
    except (AssetQuarantinedError, QuarantineCheckError) as exc:
        raise _airflow_exception(str(exc)) from exc
    return decision.as_dict()
