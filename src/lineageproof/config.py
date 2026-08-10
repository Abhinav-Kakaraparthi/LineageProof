from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    datahub_gms_url: str = os.getenv("DATAHUB_GMS_URL", "http://localhost:8080")
    datahub_gms_token: str = os.getenv("DATAHUB_GMS_TOKEN", "")
    healthcare_db_path: Path = Path(
        os.getenv(
            "HEALTHCARE_DB_PATH",
            str(Path.home() / "datahub-static-assets/datasets/healthcare/healthcare.db"),
        )
    )
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "gemma3:latest")
    mcp_command: str = os.getenv("MCP_COMMAND", shutil.which("uvx") or "uvx")
    mcp_package: str = os.getenv("MCP_PACKAGE", "mcp-server-datahub@0.5.3")
    quarantine_tag_urn: str = os.getenv(
        "LINEAGEPROOF_QUARANTINE_TAG_URN",
        "urn:li:tag:LineageProofQuarantined",
    )
    mutation_enabled: bool = os.getenv("TOOLS_IS_MUTATION_ENABLED", "true").lower() in {
        "1",
        "true",
        "yes",
    }

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.datahub_gms_token:
            errors.append("DATAHUB_GMS_TOKEN is missing from .env")
        if not self.healthcare_db_path.exists():
            errors.append(f"Healthcare database not found: {self.healthcare_db_path}")
        if shutil.which(self.mcp_command) is None and not Path(self.mcp_command).exists():
            errors.append(f"MCP command not found: {self.mcp_command}")
        return errors
