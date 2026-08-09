from lineageproof.agents import (
    _dataset_names,
    _is_grounded,
    _schema_field_names,
    schema_scope_proven,
)
from lineageproof.models import AgentFinding
from lineageproof.scenarios import SCENARIOS


def test_extracts_unique_dataset_names_from_mcp_payload():
    payload = {
        "nodes": [
            {
                "urn": "urn:li:dataset:(urn:li:dataPlatform:sqlite,"
                "healthcare.main.mart_billing,PROD)"
            },
            {
                "urn": "urn:li:dataset:(urn:li:dataPlatform:sqlite,"
                "healthcare.main.raw_patients,PROD)"
            },
        ]
    }
    assert _dataset_names(payload) == ["mart_billing", "raw_patients"]


def test_rejects_generic_agent_output():
    finding = AgentFinding(
        agent="Investigator",
        verdict="PARTIAL",
        reasoning=["The catalog contains healthcare datasets."],
        confidence=0.6,
        challenges=[],
    )
    assert not _is_grounded(
        finding,
        verdict="INCIDENT_CONFIRMED",
        required_terms=["1,215", "mart_billing", "mart_demographics"],
    )


def test_accepts_exact_grounded_output_with_formatted_count():
    finding = AgentFinding(
        agent="Investigator",
        verdict="INCIDENT_CONFIRMED",
        reasoning=[
            "The query found 1,215 violations in mart_billing.",
            "Keep mart_demographics running.",
        ],
        confidence=0.92,
        challenges=["Disproved when the same query returns zero."],
    )
    assert _is_grounded(
        finding,
        verdict="INCIDENT_CONFIRMED",
        required_terms=["1215", "mart_billing", "mart_demographics"],
    )


def test_schema_comparison_proves_negative_billing_scope():
    context = {
        "target_schema": {
            "fields": [{"fieldPath": "billing_amount"}, {"fieldPath": "hospital"}]
        },
        "protected_schema": {
            "fields": [{"fieldPath": "age"}, {"fieldPath": "hospital"}]
        },
    }
    assert _schema_field_names(context["target_schema"]) == [
        "billing_amount",
        "hospital",
    ]
    assert schema_scope_proven(SCENARIOS["negative_billing"], context)


def test_shared_name_field_blocks_selective_null_name_halt():
    context = {
        "target_schema": {"fields": [{"fieldPath": "name"}]},
        "protected_schema": {"fields": [{"fieldPath": "name"}]},
    }
    assert not schema_scope_proven(SCENARIOS["null_name"], context)
