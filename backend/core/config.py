from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUDIO_DIR = BACKEND_DIR / "storage" / "audio"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    firebase_service_account_path: str = "serviceAccountKey.json"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    hf_token: str = ""

    def service_account_file(self) -> Path:
        path = Path(self.firebase_service_account_path)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path


settings = Settings()


def ensure_audio_dir() -> Path:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    return AUDIO_DIR
