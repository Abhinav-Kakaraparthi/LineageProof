from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lineageproof.airflow_gate import (  # noqa: E402
    AssetQuarantinedError,
    QuarantineCheckError,
    require_asset_available,
)
from lineageproof.config import Settings  # noqa: E402
from lineageproof.scenarios import dataset_urn  # noqa: E402


def main() -> None:
    settings = Settings()
    assets = {
        "mart_billing": dataset_urn("mart_billing"),
        "mart_demographics": dataset_urn("mart_demographics"),
    }
    outcomes: dict[str, str] = {}

    for name, urn in assets.items():
        try:
            require_asset_available(urn, settings=settings)
        except AssetQuarantinedError as exc:
            outcomes[name] = "BLOCKED"
            print(f"BLOCKED {name}: {exc}")
        except QuarantineCheckError as exc:
            raise SystemExit(f"Gate could not verify {name}: {exc}") from exc
        else:
            outcomes[name] = "ALLOWED"
            print(f"ALLOWED {name}: quarantine tag is absent")

    expected = {
        "mart_billing": "BLOCKED",
        "mart_demographics": "ALLOWED",
    }
    if outcomes != expected:
        raise SystemExit(f"Unexpected enforcement result: {outcomes}; expected {expected}")

    print("Selective Airflow enforcement proven")


if __name__ == "__main__":
    main()
