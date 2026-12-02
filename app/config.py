"""Configuración centralizada de Quara Backend cargada desde variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_SQLITE_PATH = BASE_DIR / "base_datos" / "quara.db"


def _parse_origins(raw: str) -> List[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    app_name: str = os.getenv("APP_NAME", "Quara Fintech API")
    app_version: str = "1.0.0"
    environment: str = os.getenv("ENVIRONMENT", "development")
    currency: str = os.getenv("DEFAULT_CURRENCY", "USD")

    # Adaptable: SQLite local por defecto; PostgreSQL (Supabase/Azure) via DATABASE_URL
    database_url: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
    )

    # Seguridad y autenticación
    jwt_secret_key: str = os.getenv(
        "JWT_SECRET_KEY", "quara-dev-secret-change-in-production-2026"
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
    webhook_shared_secret: str = os.getenv(
        "WEBHOOK_SHARED_SECRET", "quara-webhook-sim-secret"
    )
    allowed_origins: List[str] = field(
        default_factory=lambda: _parse_origins(
            os.getenv(
                "ALLOWED_ORIGINS",
                "http://127.0.0.1:8001,http://localhost:8001,http://127.0.0.1:8000,http://localhost:8000",
            )
        )
    )
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(2 * 1024 * 1024)))

    # OpenRouter LLM (clave solo en backend, nunca en frontend)
    llm_provider: str = os.getenv("LLM_PROVIDER", "openrouter")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    openrouter_base_url: str = os.getenv(
        "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
    )
    openrouter_model: str = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
    openrouter_fallback_model: str = os.getenv(
        "OPENROUTER_FALLBACK_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
    )
    openrouter_site_url: str = os.getenv(
        "OPENROUTER_SITE_URL", "http://localhost:8001"
    )
    openrouter_app_name: str = os.getenv("OPENROUTER_APP_NAME", "Quara")
    openrouter_timeout_seconds: float = float(
        os.getenv("OPENROUTER_TIMEOUT_SECONDS", "25")
    )

    @property
    def db_engine_name(self) -> str:
        return "postgresql" if self.database_url.startswith("postgres") else "sqlite"


settings = Settings()
