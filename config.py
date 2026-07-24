"""Application configuration loaded from the project-local .env file."""

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

# Load values from wtp-bot/.env regardless of the current working directory.
load_dotenv(dotenv_path=ENV_FILE)


def _required_env(name: str) -> str:
    """Return a required environment variable or raise a clear startup error."""
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            f"Add it to {ENV_FILE}."
        )
    return value


@dataclass(frozen=True)
class Settings:
    whatsapp_token: str
    phone_number_id: str
    verify_token: str
    group_id: str
    admin_number: str


def load_settings() -> Settings:
    """Build an immutable application settings object from environment values."""
    return Settings(
        whatsapp_token=_required_env("WHATSAPP_TOKEN"),
        phone_number_id=_required_env("PHONE_NUMBER_ID"),
        verify_token=_required_env("VERIFY_TOKEN"),
        group_id=_required_env("GROUP_ID"),
        admin_number=_required_env("ADMIN_NUMBER"),
    )


settings = load_settings()
