from __future__ import annotations

from datetime import datetime

from airflow.decorators import dag, task

from lineageproof.airflow_gate import airflow_quarantine_gate
from lineageproof.scenarios import dataset_urn


BILLING_URN = dataset_urn("mart_billing")
DEMOGRAPHICS_URN = dataset_urn("mart_demographics")


@dag(
    dag_id="lineageproof_quarantine_gate_demo",
    description="Block only the DataHub asset quarantined by LineageProof",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["datahub", "lineageproof", "governance"],
)
def lineageproof_quarantine_gate_demo():
    @task(task_id="gate_mart_billing", retries=0)
    def gate_billing() -> dict:
        return airflow_quarantine_gate(BILLING_URN)

    @task(task_id="build_mart_billing")
    def build_billing() -> None:
        print("Billing branch ran")

    @task(task_id="gate_mart_demographics", retries=0)
    def gate_demographics() -> dict:
        return airflow_quarantine_gate(DEMOGRAPHICS_URN)

    @task(task_id="build_mart_demographics")
    def build_demographics() -> None:
        print("Demographics branch ran")

    billing_gate = gate_billing()
    billing_build = build_billing()
    demographics_gate = gate_demographics()
    demographics_build = build_demographics()

    billing_gate >> billing_build
    demographics_gate >> demographics_build


lineageproof_quarantine_gate_demo()
