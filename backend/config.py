from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_MODEL = "hf.co/yandex/YandexGPT-5-Lite-8B-instruct-GGUF:Q4_K_M"
DEFAULT_CORS = (
    "http://localhost:8501",
    "http://127.0.0.1:8501",
    "http://localhost:7860",
    "http://127.0.0.1:7860",
)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if not raw:
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else ROOT / path


def _env_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if raw is None:
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    """Настройки backend. Читаются из окружения один раз при старте."""

    db_path: Path = ROOT / "backend" / "data" / "app.db"
    prompts_file: Path = ROOT / "prompts" / "data" / "prompts.json"
    editor_file: Path = ROOT / "prompts" / "editor.json"
    taxonomy_file: Path = ROOT / "prompts" / "data" / "taxonomy.json"

    # Хранить ли текст запросов/ответов в истории. По умолчанию выключено:
    # в БД попадают только метаданные (требование по конфиденциальности).
    log_content: bool = False
    # Демо-режим без Ollama: детерминированный ответ-заглушка.
    fake_llm: bool = False
    cors_origins: tuple[str, ...] = DEFAULT_CORS

    llm_backend: str = "ollama"
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = DEFAULT_MODEL
    llm_timeout: float = 180.0
    llm_retries: int = 1

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=_env_path("APP_DB_PATH", cls.db_path),
            prompts_file=_env_path("APP_PROMPTS_FILE", cls.prompts_file),
            editor_file=_env_path("APP_EDITOR_FILE", cls.editor_file),
            taxonomy_file=_env_path("APP_TAXONOMY_FILE", cls.taxonomy_file),
            log_content=_env_bool("APP_LOG_CONTENT", False),
            fake_llm=_env_bool("APP_FAKE_LLM", False),
            cors_origins=_env_list("APP_CORS_ORIGINS", DEFAULT_CORS),
            llm_backend=os.getenv("LLM_BACKEND", "ollama"),
            llm_base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434"),
            llm_model=os.getenv("LLM_MODEL", DEFAULT_MODEL),
            llm_timeout=float(os.getenv("LLM_TIMEOUT", "180")),
            llm_retries=int(os.getenv("LLM_RETRIES", "1")),
        )
