from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import IncidentScenario, SqlEvidence


def collect_sql_evidence(db_path: Path, scenario: IncidentScenario) -> SqlEvidence:
    if not db_path.exists():
        raise FileNotFoundError(f"Healthcare database not found: {db_path}")

    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        connection.row_factory = sqlite3.Row
        total_rows = connection.execute(
            f'SELECT COUNT(*) FROM "{scenario.source_table}"'
        ).fetchone()[0]
        count_query = (
            f'SELECT COUNT(*) FROM "{scenario.source_table}" '
            f"WHERE {scenario.condition_sql}"
        )
        affected_rows = connection.execute(count_query).fetchone()[0]
        columns = ", ".join(f'"{column}"' for column in scenario.sample_columns)
        sample_query = (
            f'SELECT {columns} FROM "{scenario.source_table}" '
            f"WHERE {scenario.condition_sql} LIMIT 5"
        )
        samples = [dict(row) for row in connection.execute(sample_query).fetchall()]

    return SqlEvidence(
        axiom_id=f"LP-{scenario.key.upper().replace('_', '-')}-001",
        scenario_key=scenario.key,
        total_rows=total_rows,
        affected_rows=affected_rows,
        affected_rate=(affected_rows / total_rows) if total_rows else 0,
        sample_rows=samples,
        query=count_query,
        source=str(db_path),
    )
