"""Application configuration, read from environment variables (or backend/.env)."""
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_prefix="DATAX_", extra="ignore")

    environment: str = "development"
    secret_key: str = ""
    storage_dir: Path = BACKEND_DIR / "storage"
    sample_dir: Path = BACKEND_DIR / "sample_data"
    database_url: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_mb: int = 50
    max_storage_mb: int = 0  # per visitor: originals, every version and trained models. 0 means no limit
    max_rows: int = 1_000_000
    max_columns: int = 500
    max_uncompressed_mb: int = 1024
    guest_days: int = 7
    # The host may erase its disk at any time, as free plans do. Visitors are told so.
    temporary_storage: bool = False
    analyses_at_once: int = 4  # each needs memory for its whole dataset
    web_dir: Path | None = None  # the built interface, when the API serves it too
    # New visitors per address every 5 minutes. High enough for a classroom or office behind one address.
    guest_max_per_window: int = 60

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_storage_bytes(self) -> int:
        return int(self.max_storage_mb * 1024 * 1024)

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def _development_secret(storage: Path) -> str:
    """Generate a signing key once and keep it, so dev sessions survive restarts."""
    path = storage / ".secret_key"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    if not settings.database_url:
        settings.database_url = f"sqlite:///{(settings.storage_dir / 'datax.db').as_posix()}"
    if not settings.secret_key:
        if settings.environment == "production":
            raise RuntimeError("DATAX_SECRET_KEY must be set when DATAX_ENVIRONMENT=production")
        settings.secret_key = _development_secret(settings.storage_dir)
    if len(settings.secret_key.encode()) < 32:
        raise RuntimeError("DATAX_SECRET_KEY must be at least 32 bytes long")
    return settings
