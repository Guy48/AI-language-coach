"""Settings, read from backend/.env or from environment variables."""

from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent
ENV_FILE = BACKEND_DIR / ".env"

# LangChain looks for API keys in the environment, so .env is loaded there.
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="COACH_")

    # The model to start with, written as "provider:model". The app can change it.
    model: str = "google_genai:gemini-3.5-flash-lite"
    # Where the app saves the model and the keys that are chosen in it.
    env_file: Path = ENV_FILE

    data_dir: Path = REPO_DIR / "data"
    content_dir: Path = REPO_DIR / "content"
    languages_dir: Path = REPO_DIR / "languages"
    evals_dir: Path = REPO_DIR / "evals"
    crossref_url: str = "https://api.crossref.org/works/"
