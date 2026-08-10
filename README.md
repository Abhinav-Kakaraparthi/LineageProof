# LineageProof

[![Tests](https://github.com/Abhinav-Kakaraparthi/LineageProof/actions/workflows/tests.yml/badge.svg)](https://github.com/Abhinav-Kakaraparthi/LineageProof/actions/workflows/tests.yml)

LineageProof is a multi-agent data incident circuit breaker powered by DataHub. It combines deterministic SQL evidence with DataHub's metadata graph, then forces an Investigator, Skeptic, and Arbiter into an adversarial verification loop. After explicit human approval, LineageProof takes a real governance action through the official DataHub MCP Server: it quarantines the affected catalog asset with a tag and saves the evidence as a linked DataHub document.

The demo answers a practical question: **when a source table is corrupted, which downstream branch must be quarantined and which branch can safely keep running?**

## Why DataHub matters

LineageProof does not treat DataHub as a search box. It uses the official MCP server to:

1. Search the catalog.
2. Read the affected entity, ownership, tags, and glossary terms.
3. Traverse upstream lineage up to three hops.
4. Compare affected and protected branch schemas with `list_schema_fields`.
5. Prove the narrowest safe action from lineage and field-level scope.
6. Apply `LineageProofQuarantined` with the MCP `add_tags` mutation only when scope is proven.
7. Persist the human-approved evidence with the MCP `save_document` mutation.

The tag is durable, machine-readable context that future humans, agents, CI gates, or orchestrators can enforce. INCONCLUSIVE results are documented but never quarantined.

## Truth protocol

Every result is a named, versioned, falsifiable claim:

- **Diverge:** collect deterministic SQL facts and DataHub context.
- **Collide:** Investigator and Skeptic argue from opposing positions.
- **Converge:** Arbiter chooses the narrowest safe action.
- **Validate:** deterministic confidence scoring plus a human approval gate.

The LLM never calculates the final confidence score and never receives direct write authority.

```mermaid
flowchart TD
    A["SQLite violation evidence"] --> D["Investigator"]
    B["DataHub lineage"] --> D
    C["DataHub schema boundary"] --> D
    D --> E["Skeptic challenge"]
    E --> F["Arbiter decision"]
    F --> G{"Human approval"}
    G -->|Verified| H["MCP quarantine tag + document"]
    G -->|Inconclusive| I["Document only; no quarantine"]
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
- Human-approved MCP `add_tags` quarantined `mart_billing` while leaving `mart_demographics` available.
- MCP `save_document` persisted the evidence and linked it to `mart_billing`.

See [`examples/sample-investigation.json`](examples/sample-investigation.json) for a machine-readable sample.

## Action semantics

`HALT_AFFECTED_BRANCH` means **quarantine this DataHub catalog asset**, not “edit or delete patient rows.” LineageProof intentionally keeps the source database read-only. The quarantine tag can be consumed by an Airflow sensor, deployment gate, CI policy, or another agent to block execution. The included MVP demonstrates the complete decision and durable DataHub mutation loop; it does not directly pause an external scheduler.

## Prerequisites

- Windows, macOS, or Linux
- Docker Desktop with at least 8 GB RAM
- Python 3.11 or 3.12
- Ollama with `gemma3:latest`
- DataHub Core 1.7.0
- DataHub MCP Server 0.5.3 (installed automatically through `uvx`)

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

This setup operation is idempotent. Runtime quarantine still occurs through the official MCP `add_tags` tool after human approval.

Verify all three dependencies:

```bash
python scripts/diagnose.py
```

## 5. Run

```bash
streamlit run app.py
```

Open <http://localhost:8501>, choose an incident, and run the adversarial verification. For a VERIFIED result, approve the quarantine-and-document action. For an INCONCLUSIVE result, the UI permits document writeback only and clearly blocks quarantine.

## Safety design

- SQLite is opened with `mode=ro`; patient records are never modified.
- Final confidence is deterministic and reproducible.
- VERIFIED + `HALT_AFFECTED_BRANCH` + nonzero violations are all required before tagging.
- INCONCLUSIVE and REJECTED results cannot receive the quarantine tag.
- The application exposes only the MCP `add_tags` and `save_document` mutations.
- Both actions require an explicit checkbox and button click.
- Tokens stay in `.env` and are never logged.

## Tests

```bash
python -m pytest -q
```

GitHub Actions runs the same suite on every push and pull request.

## License

Apache License 2.0.
