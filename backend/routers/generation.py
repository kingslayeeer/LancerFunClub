from __future__ import annotations

import logging
import sqlite3
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from llm.llm_module import (
    LLMError,
    LLMTimeoutError,
    LLMUnavailableError,
    edit_text,
    generate_document,
)

from .. import db
from ..config import Settings
from ..deps import get_conn, get_editor, get_llm, get_settings, get_taxonomy
from ..schemas import (
    DeleteResult,
    EditRequest,
    EditResponse,
    GenerateRequest,
    GenerateResponse,
    HistoryItem,
    PostprocessInfo,
)
from ..selector import PromptNotFound, select_prompt
from ..text_processing import clean_output

logger = logging.getLogger("backend.generation")
router = APIRouter(tags=["Генерация"])

TAXONOMY_KEYS = {"form": "forms", "style": "styles", "sphere": "spheres", "length": "lengths"}


def _normalize_axis(value: str | None) -> str:
    value = (value or "auto").strip()
    return "auto" if not value or value.casefold() == "auto" else value


def _validate_axis(axis: str, value: str | None, taxonomy: dict[str, Any]) -> str:
    value = _normalize_axis(value)
    if value == "auto":
        return value
    allowed = {str(item["id"]) for item in taxonomy.get(TAXONOMY_KEYS[axis], [])}
    if value not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"недопустимое значение {axis}={value!r}; допустимо: {', '.join(sorted(allowed))}",
        )
    return value


def _http_from_llm(exc: Exception) -> HTTPException:
    if isinstance(exc, LLMTimeoutError):
        status = 504
    elif isinstance(exc, LLMUnavailableError):
        status = 503
    else:
        status = 502
    return HTTPException(status_code=status, detail=str(exc))


def _record(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    endpoint: str,
    prompt_id: str | None,
    params: dict[str, Any],
    duration_s: float,
    result=None,
    error: str | None = None,
    request_payload: dict[str, Any] | None = None,
) -> int | None:
    content = None
    if settings.log_content:
        content = {"request": request_payload or {}}
        if result is not None:
            content["output"] = result.text

    try:
        return db.add_history(
            conn,
            endpoint=endpoint,
            prompt_id=prompt_id,
            params=params,
            duration_s=duration_s,
            output_tokens=result.output_tokens if result is not None else None,
            tokens_per_second=result.tokens_per_second if result is not None else None,
            success=error is None,
            error=error,
            content=content,
        )
    except sqlite3.Error:
        # История — вспомогательная функция, её сбой не должен ломать ответ.
        logger.exception("не удалось записать историю запроса")
        return None


@router.post(
    "/generate",
    response_model=GenerateResponse,
    summary="Сгенерировать документ",
    description=(
        "Полный пайплайн: валидация параметров → выбор промпта (модуль участника 5, "
        "пока эвристическая заглушка) → подстановка полей → локальная LLM "
        "(модуль участника 4) → постобработка."
    ),
)
def generate(
    req: GenerateRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
    taxonomy: dict[str, Any] = Depends(get_taxonomy),
    llm=Depends(get_llm),
) -> GenerateResponse:
    task = req.task.strip()
    if not task:
        raise HTTPException(status_code=422, detail="task не может быть пустым")

    form = _validate_axis("form", req.form, taxonomy)
    style = _validate_axis("style", req.style, taxonomy)
    sphere = _validate_axis("sphere", req.sphere, taxonomy)
    length = _validate_axis("length", req.length, taxonomy)

    entries, _ = db.list_prompts(conn, limit=10000)
    if not entries:
        raise HTTPException(status_code=503, detail="база промптов пуста")

    try:
        selection = select_prompt(
            entries,
            taxonomy,
            prompt_id=req.prompt_id,
            form=form,
            style=style,
            sphere=sphere,
            length=length,
            text=task + "\n" + (req.draft or ""),
            llm=llm,
        )
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    fields = dict(req.fields)
    if not str(fields.get("topic") or "").strip():
        fields["topic"] = task
    body = (fields.get("body") or "").strip() or (req.draft or "").strip() or task
    fields["body"] = body

    prompt_id = str(selection.entry["id"])
    request_payload = {
        "task": req.task,
        "draft": req.draft,
        "prompt_id": prompt_id,
        "params": selection.params,
        "fields": req.fields,
    }

    started = time.perf_counter()
    try:
        result = generate_document(selection.entry, fields, llm=llm)
    except (LLMUnavailableError, LLMTimeoutError, LLMError) as exc:
        duration = time.perf_counter() - started
        _record(
            conn,
            settings,
            endpoint="/generate",
            prompt_id=prompt_id,
            params=selection.params,
            duration_s=duration,
            error=str(exc),
            request_payload=request_payload,
        )
        raise _http_from_llm(exc) from exc

    duration = time.perf_counter() - started
    cleaned = clean_output(result.text)
    text = cleaned.text or result.text.strip()
    history_id = _record(
        conn,
        settings,
        endpoint="/generate",
        prompt_id=prompt_id,
        params=selection.params,
        duration_s=duration,
        result=result,
        request_payload=request_payload,
    )

    return GenerateResponse(
        text=text,
        prompt_id=prompt_id,
        prompt_meta=selection.entry.get("meta") or {},
        params=selection.params,
        sources=selection.sources,
        selection={
            "method": selection.method,
            "score": selection.score,
            "alternatives": selection.alternatives,
            "relaxed": selection.relaxed,
        },
        generation={
            "model": result.model,
            "seconds": result.seconds,
            "prompt_tokens": result.prompt_tokens,
            "output_tokens": result.output_tokens,
            "tokens_per_second": result.tokens_per_second,
        },
        postprocess={
            "changed": cleaned.changed,
            "words": cleaned.words,
            "chars": cleaned.chars,
        },
        history_id=history_id,
    )


@router.post(
    "/edit",
    response_model=EditResponse,
    summary="Отредактировать готовый текст",
    description="Промпт-редактор из prompts/editor.json: вычищает канцеляризмы и структурирует текст.",
)
def edit(
    req: EditRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
    editor: dict[str, Any] = Depends(get_editor),
    llm=Depends(get_llm),
) -> EditResponse:
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="text не может быть пустым")

    style = req.style.strip().lower()
    if style not in {"official", "neutral", "friendly"}:
        raise HTTPException(status_code=422, detail="style: official, neutral или friendly")
    length = req.length.strip().lower()
    if length not in {"short", "standard", "long"}:
        raise HTTPException(status_code=422, detail="length: short, standard или long")

    prompt_id = str(editor.get("id") or "editor_cleanup")
    params = {"style": style, "length": length}
    request_payload = {"text": req.text, "style": style, "length": length}

    started = time.perf_counter()
    try:
        result = edit_text(req.text, style=style, length=length, editor=editor, llm=llm)
    except (LLMUnavailableError, LLMTimeoutError, LLMError) as exc:
        duration = time.perf_counter() - started
        _record(
            conn,
            settings,
            endpoint="/edit",
            prompt_id=prompt_id,
            params=params,
            duration_s=duration,
            error=str(exc),
            request_payload=request_payload,
        )
        raise _http_from_llm(exc) from exc

    duration = time.perf_counter() - started
    cleaned = clean_output(result.text)
    text = cleaned.text or result.text.strip()
    history_id = _record(
        conn,
        settings,
        endpoint="/edit",
        prompt_id=prompt_id,
        params=params,
        duration_s=duration,
        result=result,
        request_payload=request_payload,
    )

    return EditResponse(
        text=text,
        prompt_id=prompt_id,
        params=params,
        sources={"style": "explicit", "length": "explicit"},
        generation={
            "model": result.model,
            "seconds": result.seconds,
            "prompt_tokens": result.prompt_tokens,
            "output_tokens": result.output_tokens,
            "tokens_per_second": result.tokens_per_second,
        },
        postprocess={
            "changed": cleaned.changed,
            "words": cleaned.words,
            "chars": cleaned.chars,
        },
        history_id=history_id,
    )


@router.get("/history", response_model=list[HistoryItem], summary="История запросов")
def history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict[str, Any]]:
    return db.list_history(conn, limit=limit, offset=offset)


@router.delete("/history", response_model=DeleteResult, summary="Очистить историю")
def clear_history(conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResult:
    return DeleteResult(deleted=db.clear_history(conn))
