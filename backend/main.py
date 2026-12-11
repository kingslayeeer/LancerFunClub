from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from llm.llm_module import LLMGenerator

from . import __version__, db
from .config import Settings
from .deps import get_llm, get_settings, get_taxonomy
from .fake_llm import FakeLLM
from .routers import router as api_router

logger = logging.getLogger("backend")

OPENAPI_TAGS = [
    {"name": "Генерация", "description": "Генерация и редактирование документов, история запросов."},
    {"name": "Промпты", "description": "Просмотр и CRUD базы промптов."},
    {"name": "Служебные", "description": "Health-check, классификатор параметров."},
]


def _load_json(path: Path, what: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"не найден {what}: {path}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"некорректный JSON в {what} ({path}): {exc}") from exc


def _load_prompts(path: Path) -> list[dict[str, Any]]:
    data = _load_json(path, "файл промптов")
    prompts = data.get("prompts") if isinstance(data, dict) else data
    if not isinstance(prompts, list):
        raise RuntimeError(f"ожидался список промптов в {path}")
    for entry in prompts:
        if not isinstance(entry, dict) or not entry.get("id") or not entry.get("meta") or not entry.get("prompt"):
            raise RuntimeError(f"у промпта в {path} нет обязательных полей id/meta/prompt")
    return prompts


def _build_llm_factory(settings: Settings) -> Callable[[], Any]:
    if settings.fake_llm:
        return FakeLLM

    def factory() -> LLMGenerator:
        return LLMGenerator(
            model=settings.llm_model,
            backend=settings.llm_backend,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout,
            retries=settings.llm_retries,
        )

    return factory


def create_app(
    settings: Settings | None = None,
    llm_factory: Callable[[], Any] | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()

    taxonomy = _load_json(settings.taxonomy_file, "классификатор параметров")
    editor = _load_json(settings.editor_file, "промпт-редактор")
    prompts = _load_prompts(settings.prompts_file)
    db.init_db(settings.db_path, prompts)

    app = FastAPI(
        title="LancerFunClub — генератор деловых документов",
        description=(
            "Backend MVP. Локальная LLM, конфиденциальные тексты не уходят во внешние сервисы.\n\n"
            "Пайплайн: запрос → выбор промпта → подстановка полей → генерация → постобработка.\n\n"
            "Модуль выбора промпта (участник 5) пока заменён эвристической заглушкой; "
            "модуль генерации — `llm.llm_module` (участник 4)."
        ),
        version=__version__,
        openapi_tags=OPENAPI_TAGS,
    )

    app.state.settings = settings
    app.state.taxonomy = taxonomy
    app.state.editor = editor
    app.state.llm_factory = llm_factory or _build_llm_factory(settings)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(api_router)

    @app.get("/", tags=["Служебные"], summary="Корень API")
    def root() -> dict[str, str]:
        return {
            "name": "LancerFunClub backend",
            "version": __version__,
            "docs": "/docs",
            "openapi": "/openapi.json",
        }

    @app.get("/health", tags=["Служебные"], summary="Health-check")
    def health(
        check_llm: bool = Query(default=True, description="Проверять доступность модели"),
        settings: Settings = Depends(get_settings),
        llm=Depends(get_llm),
    ) -> dict[str, Any]:
        llm_info: dict[str, Any] = {
            "backend": getattr(llm, "backend", "fake" if settings.fake_llm else settings.llm_backend),
            "model": getattr(llm, "model", settings.llm_model),
        }
        status = "ok"
        if check_llm:
            try:
                available = bool(llm.is_available())
            except Exception:  # noqa: BLE001 — health не должен падать из-за модели
                logger.exception("ошибка проверки доступности LLM")
                available = False
            llm_info["available"] = available
            if not available:
                status = "degraded"
        return {
            "status": status,
            "version": __version__,
            "database": str(settings.db_path),
            "fake_llm": settings.fake_llm,
            "log_content": settings.log_content,
            "llm": llm_info,
        }

    @app.get("/taxonomy", tags=["Служебные"], summary="Классификатор параметров")
    def taxonomy_endpoint(taxonomy: dict[str, Any] = Depends(get_taxonomy)) -> dict[str, Any]:
        return taxonomy

    return app
