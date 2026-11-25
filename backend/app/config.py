from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VISOR_")

    database_url: str = "sqlite:///./data/visor.db"
    data_dir: Path = Path("./data")
    webodm_url: str = "http://localhost:8000"
    webodm_username: str = ""
    webodm_password: str = ""
