"""Central configuration. Values come from environment variables (or a local .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    data_dir: Path = ROOT / os.getenv("P2P_DATA_DIR", "var")
    database_url: str | None = os.getenv("P2P_DATABASE_URL")
    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    llm_model: str = os.getenv("P2P_LLM_MODEL", "qwen3.5:9b")
    embed_model: str = os.getenv("P2P_EMBED_MODEL", "bge-m3")
    embed_dim: int = 1024
    # Ollama defaults to a 4k context on small GPUs: too small for an agent with tool schemas.
    llm_num_ctx: int = int(os.getenv("P2P_LLM_NUM_CTX", "16384"))

    @property
    def generated_dir(self) -> Path:
        return self.root / "data" / "generated"

    @property
    def raw_dir(self) -> Path:
        return self.root / "data" / "raw"


settings = Settings()
