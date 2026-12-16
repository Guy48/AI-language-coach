"""Settings, read from backend/.env or from environment variables."""

from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent

# LangChain looks for API keys in the environment, so .env is loaded there.
load_dotenv(BACKEND_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="COACH_")

    # Written as "provider:model".
    model: str = "google_genai:gemini-3.5-flash-lite"
    # A different model for some agents, such as {"evaluation": "anthropic:claude-opus-5-5"}.
    agent_models: dict[str, str] = {}
    # How many seconds a model gets for each reply.
    model_timeout: float = 120

    data_dir: Path = REPO_DIR / "data"
    content_dir: Path = REPO_DIR / "content"
    languages_dir: Path = REPO_DIR / "languages"
    evals_dir: Path = REPO_DIR / "evals"
    crossref_url: str = "https://api.crossref.org/works/"
