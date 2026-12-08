import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()

WS_URL = "wss://hackathon.devcare.io.vn/api/v1/ws/tracks/abb9378b-0c79-4cc0-a379-8c8ab8cf8ffe"


def _env(name: str, default: str):
    return field(default_factory=lambda: os.getenv(name, default))


@dataclass
class Settings:
    llm_mode: str = _env("LLM_MODE", "mock")
    llm_base_url: str = _env("LLM_BASE_URL", "https://api.deepseek.com")
    llm_api_key: str = _env("LLM_API_KEY", "")
    llm_model: str = _env("LLM_MODEL", "deepseek-chat")
    llm_timeout: str = _env("LLM_TIMEOUT", "10")
    data_dir: str = _env("DATA_DIR", "data/mock")
    db_path: str = _env("DB_PATH", "data/app.db")
    ws_url: str = _env("WS_URL", WS_URL)
    ingest: str = _env("INGEST", "off")
