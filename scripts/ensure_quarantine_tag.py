from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datahub.emitter.mcp import MetadataChangeProposalWrapper  # noqa: E402
from datahub.emitter.rest_emitter import DatahubRestEmitter  # noqa: E402
from datahub.metadata.schema_classes import TagPropertiesClass  # noqa: E402

from lineageproof.config import Settings  # noqa: E402


TAG_NAME = "LineageProofQuarantined"
TAG_DESCRIPTION = (
    "Affected asset quarantined by LineageProof after verified evidence "
    "and explicit human approval."
)


def main() -> None:
    settings = Settings()
    if not settings.datahub_gms_token:
        raise SystemExit("DATAHUB_GMS_TOKEN is missing from .env")
    expected_urn = f"urn:li:tag:{TAG_NAME}"
    if settings.quarantine_tag_urn != expected_urn:
        raise SystemExit(
            "LINEAGEPROOF_QUARANTINE_TAG_URN must match "
            f"{expected_urn} for this setup script"
        )

    emitter = DatahubRestEmitter(
        settings.datahub_gms_url,
        token=settings.datahub_gms_token,
    )
    emitter.emit(
        MetadataChangeProposalWrapper(
            entityUrn=expected_urn,
            aspect=TagPropertiesClass(
                name=TAG_NAME,
                description=TAG_DESCRIPTION,
            ),
        )
    )
    print(f"Quarantine tag ready: {expected_urn}")


if __name__ == "__main__":
    main()
