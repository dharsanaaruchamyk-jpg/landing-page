"""Configuration settings for the Order Service."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Application settings loaded from environment variables."""

    APP_NAME: str = "E-Commerce Order Service"
    APP_VERSION: str = "1.0.0"

    def __init__(self) -> None:
        self.jwt_secret_key: str = os.getenv("JWT_SECRET_KEY", "").strip()
        if not self.jwt_secret_key:
            raise RuntimeError(
                "JWT_SECRET_KEY environment variable is required and cannot be empty."
            )

        self.internal_service_secret: str = os.getenv(
            "INTERNAL_SERVICE_SECRET", ""
        ).strip()
        if not self.internal_service_secret:
            raise RuntimeError(
                "INTERNAL_SERVICE_SECRET environment variable is required and cannot be empty."
            )

        self.jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
        self.catalog_service_url: str = os.getenv(
            "CATALOG_SERVICE_URL", "http://catalog-service:8002"
        ).rstrip("/")
        self.service_request_timeout: float = float(
            os.getenv("SERVICE_REQUEST_TIMEOUT", "5.0")
        )
        self.database_url: str = (
            os.getenv("ORDER_DATABASE_URL")
            or os.getenv("DATABASE_URL")
            or "sqlite:///./data/orders.db"
        )
        self._ensure_sqlite_directory()

    def _ensure_sqlite_directory(self) -> None:
        """Create parent directory for file-based SQLite databases if missing."""
        if self.database_url.startswith("sqlite:///"):
            raw_path = self.database_url.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                db_path = Path(raw_path)
                db_path.parent.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    """Return validated application settings."""
    return Settings()
