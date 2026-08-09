from __future__ import annotations

import sqlite3

from lineageproof.models import IncidentScenario
from lineageproof.sql_evidence import collect_sql_evidence


def test_collects_negative_billing_evidence(tmp_path):
    db = tmp_path / "test.db"
    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE raw_patients (name TEXT, billing_amount REAL, date_of_admission TEXT)"
        )
        connection.executemany(
            "INSERT INTO raw_patients VALUES (?, ?, ?)",
            [("A", 10, "2026-01-01"), ("B", -5, "2026-01-02")],
        )

    scenario = IncidentScenario(
        key="negative_billing",
        title="Negative billing",
        description="test",
        source_table="raw_patients",
        condition_sql="billing_amount < 0",
        sample_columns=["name", "billing_amount"],
        impact_fields=["billing_amount"],
        affected_branch="mart_billing",
        unaffected_branch="mart_demographics",
        target_urn="urn:test",
        kill_surface="No values below zero",
    )
    result = collect_sql_evidence(db, scenario)
    assert result.total_rows == 2
    assert result.affected_rows == 1
    assert result.affected_rate == 0.5
    assert result.sample_rows[0]["name"] == "B"


def test_casts_text_age_before_numeric_comparison(tmp_path):
    db = tmp_path / "ages.db"
    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE raw_patients "
            "(name TEXT, age TEXT, medical_condition TEXT)"
        )
        connection.executemany(
            "INSERT INTO raw_patients VALUES (?, ?, ?)",
            [
                ("Valid", "35", "None"),
                ("Negative", "-4", "None"),
                ("Too old", "145", "None"),
            ],
        )

    scenario = IncidentScenario(
        key="invalid_age",
        title="Invalid age",
        description="test",
        source_table="raw_patients",
        condition_sql="CAST(age AS INTEGER) < 0 OR CAST(age AS INTEGER) > 120",
        sample_columns=["name", "age", "medical_condition"],
        impact_fields=["age"],
        affected_branch="mart_demographics",
        unaffected_branch="mart_billing",
        target_urn="urn:test",
        kill_surface="All ages are in range",
    )
    result = collect_sql_evidence(db, scenario)
    assert result.total_rows == 3
    assert result.affected_rows == 2
