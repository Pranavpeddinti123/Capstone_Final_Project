from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Calendar-Aware Smart Manufacturing Optimizer"
    database_url: str = "sqlite:///./optimizer.db"
    timezone: str = "UTC"
    model_dir: Path = Path("models")
    artifact_dir: Path = Path("artifacts")

    model_config = SettingsConfigDict(env_prefix="OPTIMIZER_", env_file=".env")
