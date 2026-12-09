from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings from the environment.

    Holds secrets plus the few bootstrap values used before the database is
    available; per-installation and per-user options live in the settings table.
    """

    bot_token: str = ""
    admin_password: str = ""
    secret_key: str = ""
    fcm_project_id: str = ""
    fcm_credentials_file: str = ""
    database_path: str = "data/remember.db"
    release_manifest: str = "downloads/latest.json"
    asset_version: str = "2026-12-09.2"
    tz: str = "Europe/Moscow"
    host: str = "0.0.0.0"
    port: int = 8000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


settings = get_settings()