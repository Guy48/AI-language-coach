"""Application settings, read from COACH_* environment variables or backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="COACH_", env_file=BACKEND_DIR / ".env", extra="ignore"
    )

    # The API has no login, so it listens on this machine only.
    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: Path = REPO_DIR / "data"
    content_dir: Path = REPO_DIR / "content"
    languages_dir: Path = REPO_DIR / "languages"
    techniques_file: Path = REPO_DIR / "language-learning-techniques.md"
    evals_dir: Path = REPO_DIR / "evals"

    # Downloaded files are deleted once imported, unless you want to keep them while developing.
    keep_downloads: bool = False
    crossref_url: str = "https://api.crossref.org/works/"

    ollama_url: str = "http://127.0.0.1:11434"
    # Longer contexts need more memory and make every local reply slower.
    ollama_context_tokens: int = 8192
    lmstudio_url: str = "http://127.0.0.1:1234/v1"


@lru_cache
def get_settings() -> Settings:
    return Settings()
