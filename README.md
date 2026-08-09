# LineageProof

LineageProof is a multi-agent data incident circuit breaker powered by DataHub. It combines deterministic SQL evidence with DataHub's metadata graph, then forces an Investigator, Skeptic, and Arbiter into an adversarial verification loop. After a human approves the result, LineageProof writes a durable analysis document back to DataHub through the official MCP server.

The demo answers a practical question: **when a source table is corrupted, which downstream branch must stop and which branch can safely keep running?**

## Why DataHub matters

LineageProof does not treat DataHub as a search box. It uses the official MCP server to:

1. Search the catalog.
2. Read the affected entity, ownership, tags, and glossary terms.
3. Traverse upstream lineage up to three hops.
4. Compare affected and protected branch schemas with `list_schema_fields`.
5. Link the evidence to the exact affected asset.
6. Write the human-approved verification back as a DataHub document.

That final writeback makes the decision durable context for the next person or agent.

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
    G -->|Approved| H["DataHub document writeback"]
    G -->|Rejected| I["No mutation"]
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
- Human-approved `save_document` writeback persisted the analysis and linked it to `mart_billing`.

See [`examples/sample-investigation.json`](examples/sample-investigation.json) for a machine-readable sample.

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

Set `DATAHUB_GMS_TOKEN` and the absolute `HEALTHCARE_DB_PATH` in `.env`. The `.env` file is gitignored.

Verify all three dependencies:

```bash
python scripts/diagnose.py
```

## 5. Run

```bash
streamlit run app.py
```

Open <http://localhost:8501>, choose an incident, and run the adversarial verification. Review the generated document and approve writeback. The new document appears in DataHub under **Documents** and is linked to the affected dataset.

## Safety design

- SQLite is opened with `mode=ro`.
- Final confidence is deterministic and reproducible.
- Mutation tools are enabled at the server, but the application exposes only `save_document`.
- Writeback requires an explicit checkbox and button click.
- Tokens stay in `.env` and are never logged.

## Tests

```bash
pytest
```

## License

Apache License 2.0.
