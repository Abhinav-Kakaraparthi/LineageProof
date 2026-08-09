from __future__ import annotations

from .models import IncidentScenario


def dataset_urn(table: str) -> str:
    return (
        "urn:li:dataset:(urn:li:dataPlatform:sqlite,"
        f"healthcare.main.{table},PROD)"
    )


SCENARIOS: dict[str, IncidentScenario] = {
    "negative_billing": IncidentScenario(
        key="negative_billing",
        title="Negative billing amounts",
        description="Charges below zero can corrupt revenue reporting.",
        source_table="raw_patients",
        condition_sql="CAST(billing_amount AS REAL) < 0",
        sample_columns=["name", "billing_amount", "date_of_admission"],
        impact_fields=["billing_amount"],
        affected_branch="mart_billing",
        unaffected_branch="mart_demographics",
        target_urn=dataset_urn("mart_billing"),
        kill_surface="Disproved if no raw billing amount is below zero.",
    ),
    "invalid_age": IncidentScenario(
        key="invalid_age",
        title="Impossible patient ages",
        description="Ages outside 0-120 invalidate demographic analysis.",
        source_table="raw_patients",
        condition_sql="CAST(age AS INTEGER) < 0 OR CAST(age AS INTEGER) > 120",
        sample_columns=["name", "age", "medical_condition"],
        impact_fields=["age"],
        affected_branch="mart_demographics",
        unaffected_branch="mart_billing",
        target_urn=dataset_urn("mart_demographics"),
        kill_surface="Disproved if every patient age is between 0 and 120.",
    ),
    "null_name": IncidentScenario(
        key="null_name",
        title="Missing patient names",
        description="Null identities make demographic records incomplete.",
        source_table="raw_patients",
        condition_sql="name IS NULL OR TRIM(name) = ''",
        sample_columns=["name", "age", "hospital"],
        impact_fields=["name"],
        affected_branch="mart_demographics",
        unaffected_branch="mart_billing",
        target_urn=dataset_urn("mart_demographics"),
        kill_surface="Disproved if every patient record has a non-empty name.",
    ),
    "date_swap": IncidentScenario(
        key="date_swap",
        title="Admission and discharge dates swapped",
        description="Discharge before admission creates a negative length of stay.",
        source_table="raw_patients",
        condition_sql="date(date_of_admission) > date(discharge_date)",
        sample_columns=["name", "date_of_admission", "discharge_date"],
        impact_fields=["date_of_admission", "discharge_date"],
        affected_branch="mart_billing",
        unaffected_branch="mart_demographics",
        target_urn=dataset_urn("mart_billing"),
        kill_surface="Disproved if every discharge date is on or after admission.",
    ),
}
