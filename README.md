# LineageProof

[![Tests](https://github.com/Abhinav-Kakaraparthi/LineageProof/actions/workflows/tests.yml/badge.svg)](https://github.com/Abhinav-Kakaraparthi/LineageProof/actions/workflows/tests.yml)

LineageProof is a multi-agent data incident circuit breaker powered by DataHub. It combines deterministic SQL evidence with DataHub's metadata graph, then forces an Investigator, Skeptic, and Arbiter into an adversarial verification loop. After explicit human approval, LineageProof takes a real governance action through the official DataHub MCP Server: it quarantines the affected catalog asset with a tag and saves the evidence as a linked DataHub document. An Airflow enforcement adapter reads that tag before execution and blocks only the quarantined branch.

The demo answers a practical question: **when a source table is corrupted, which downstream branch must be stopped and which branch can safely keep running?**

## Why DataHub matters

LineageProof does not treat DataHub as a search box. It uses DataHub to:

1. Search the catalog through the official MCP server.
2. Read the affected entity, ownership, tags, and glossary terms.
3. Traverse upstream lineage up to three hops.
4. Compare affected and protected branch schemas with `list_schema_fields`.
5. Prove the narrowest safe action from lineage and field-level scope.
6. Apply `LineageProofQuarantined` with MCP `add_tags` only when scope is proven.
7. Persist the human-approved evidence with MCP `save_document`.
8. Re-read the durable tag with DataHub's Python SDK before an Airflow branch runs.

INCONCLUSIVE results are documented but never quarantined. Airflow fails closed if it cannot verify DataHub's current state.

## Truth and enforcement protocol

Every result is a named, versioned, falsifiable claim:

- **Diverge:** collect deterministic SQL facts and DataHub context.
- **Collide:** Investigator and Skeptic argue from opposing positions.
- **Converge:** Arbiter chooses the narrowest safe action.
- **Validate:** deterministic confidence scoring plus a human approval gate.
- **Enforce:** Airflow consumes the approved DataHub quarantine state at task runtime.

The LLM never calculates the final confidence score and never receives direct write authority.

```mermaid
flowchart TD
    A["SQL + DataHub evidence"] --> B["Adversarial agents"]
    B --> C{"Human approval"}
    C -->|Verified| D["MCP tag + document"]
    D --> E["Airflow runtime gate"]
    C -->|Inconclusive| F["Document only"]
```

## Demo dataset

The project uses DataHub's official Apache-compatible healthcare sample: approximately 55,500 synthetic patient records arranged as a forking pipeline.

```text
raw_patients -> staging_patients -> mart_billing
                                -> mart_demographics
```

Planted incidents include negative billing, impossible ages, null names, and swapped dates. Source data is opened in SQLite read-only mode.

The main demo produced a verified result from the committed sample database:

- **1,215 / 55,500** negative billing rows detected by live SQL.
- DataHub lineage traced `raw_patients -> staging_patients -> mart_billing`.
- DataHub schemas proved `billing_amount` exists in `mart_billing` but not `mart_demographics`.
- The Arbiter selected `HALT_AFFECTED_BRANCH` with **98.1%** deterministic confidence.
- Human-approved MCP `add_tags` quarantined `mart_billing` while leaving `mart_demographics` untagged.
- MCP `save_document` persisted the evidence and linked it to `mart_billing`.
- The runtime gate blocked `mart_billing` and allowed `mart_demographics` to continue.

See [`examples/sample-investigation.json`](examples/sample-investigation.json) for a machine-readable investigation.

## Action semantics

`HALT_AFFECTED_BRANCH` has two explicit effects:

1. LineageProof applies a machine-readable quarantine tag to the proven affected DataHub asset after human approval.
2. Airflow DAGs that include `airflow_quarantine_gate` read that tag immediately before branch execution and raise `AirflowException` when it is present.

This does not edit or delete patient rows, and it does not modify unrelated DAGs. Enforcement is opt-in per protected Airflow branch by placing the gate directly upstream of that branch.

## Prerequisites

- Windows, macOS, or Linux
- Docker Desktop with at least 8 GB RAM
- Python 3.11 or 3.12
- Ollama with `gemma3:latest`
- DataHub Core 1.7.0
- DataHub MCP Server 0.5.3, installed automatically through `uvx`
- Apache Airflow only when running the example DAG; the local gate demo does not require it

## 1. Start DataHub Core

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
ollama pull gemma3:latest
datahub docker quickstart
```

Open <http://localhost:9002> and sign in with `datahub` / `datahub`.

## 2. Load the official healthcare graph

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/datahub-project/static-assets.git ../datahub-static-assets
git -C ../datahub-static-assets sparse-checkout set datasets/healthcare
cd ../datahub-static-assets/datasets/healthcare
datahub ingest -c ingest.yaml
python add_lineage.py
python add_metadata.py
cd ../../../LineageProof
```

## 3. Enable MCP authentication

Restart quickstart with the included override and local signing secrets. Do not commit the secrets. Keep the same values for later restarts so generated tokens remain valid.

```powershell
$env:HOME = $env:USERPROFILE
$env:DATAHUB_TOKEN_SERVICE_SIGNING_KEY = ([guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N"))
$env:DATAHUB_TOKEN_SERVICE_SALT = [guid]::NewGuid().ToString("N")
datahub docker quickstart -f "$env:USERPROFILE\.datahub\quickstart\docker-compose.yml" -f ".\docker-compose.auth.yml" --no-pull-images
```

Generate a local personal access token under **Settings -> Access Tokens**.

## 4. Configure LineageProof

```bash
cp .env.example .env
```

Set `DATAHUB_GMS_TOKEN` and the absolute `HEALTHCARE_DB_PATH` in `.env`. The `.env` file is gitignored. Then create or update the one tag that the MCP action references:

```bash
python scripts/ensure_quarantine_tag.py
```

This setup operation is idempotent. Runtime quarantine still occurs through MCP `add_tags` after human approval.

Verify the dependencies:

```bash
python scripts/diagnose.py
```

## 5. Run LineageProof

```bash
streamlit run app.py
```

Open <http://localhost:8501>, choose an incident, and run the adversarial verification. For a VERIFIED result, approve the quarantine-and-document action. For an INCONCLUSIVE result, the UI permits document writeback only and clearly blocks quarantine.

## 6. Prove selective scheduler enforcement

After the main demo has quarantined `mart_billing`, run:

```bash
python scripts/demo_airflow_gate.py
```

Expected result:

```text
BLOCKED mart_billing: ... LineageProofQuarantined is present
ALLOWED mart_demographics: quarantine tag is absent
Selective Airflow enforcement proven
```

The script uses the same read-only DataHub tag check as the Airflow adapter. It makes no metadata or source-data mutations.

## 7. Use the gate in Airflow

Install this project in the Airflow worker environment, provide `DATAHUB_GMS_URL`, `DATAHUB_GMS_TOKEN`, and `LINEAGEPROOF_QUARANTINE_TAG_URN`, then copy [`examples/airflow/lineageproof_quarantine_gate_dag.py`](examples/airflow/lineageproof_quarantine_gate_dag.py) into the Airflow DAGs folder.

The example creates two independent paths:

| Airflow path | DataHub state | Result |
|---|---|---|
| `gate_mart_billing -> build_mart_billing` | Quarantine tag present | Gate raises `AirflowException`; billing build is blocked |
| `gate_mart_demographics -> build_mart_demographics` | Quarantine tag absent | Gate succeeds; demographics build runs |

If Airflow runs in Docker while DataHub runs on the host, set `DATAHUB_GMS_URL` to the address reachable from the Airflow worker, such as `http://host.docker.internal:8080` on Docker Desktop.

## Safety design

- SQLite is opened with `mode=ro`; patient records are never modified.
- Final confidence is deterministic and reproducible.
- VERIFIED + `HALT_AFFECTED_BRANCH` + nonzero violations are all required before tagging.
- INCONCLUSIVE and REJECTED results cannot receive the quarantine tag.
- The application exposes only MCP `add_tags` and `save_document` mutations.
- Both mutations require an explicit checkbox and button click.
- The Airflow adapter performs read-only tag retrieval through DataHub's Python SDK.
- A quarantined asset raises `AirflowException`; the protected branch is checked independently.
- If DataHub cannot be checked, the gate fails closed instead of silently bypassing quarantine.
- Tokens stay in environment configuration and are never logged.

## Tests

```bash
python -m pytest -q
```

Tests cover quarantine eligibility, MCP writeback, read-only gate decisions, Airflow exception conversion, unavailable-DataHub fail-closed behavior, and selective two-branch enforcement. GitHub Actions runs the suite on every push and pull request.

## License

Apache License 2.0.
