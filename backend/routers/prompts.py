from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .. import db
from ..deps import get_conn, get_taxonomy
from ..schemas import PromptEntry, PromptListResponse

router = APIRouter(prefix="/prompts", tags=["Промпты"])

TAXONOMY_KEYS = {"form": "forms", "style": "styles", "sphere": "spheres", "length": "lengths"}


def _validate_entry(entry: PromptEntry, taxonomy: dict[str, Any]) -> None:
    meta = entry.meta
    for axis, key in TAXONOMY_KEYS.items():
        allowed = {str(item["id"]) for item in taxonomy.get(key, [])}
        value = getattr(meta, axis)
        if value not in allowed:
            raise HTTPException(
                status_code=422,
                detail=f"meta.{axis}={value!r} отсутствует в taxonomy; допустимо: {', '.join(sorted(allowed))}",
            )
    if not entry.prompt.system.strip():
        raise HTTPException(status_code=422, detail="prompt.system не может быть пустым")
    if not entry.prompt.user_template.strip():
        raise HTTPException(status_code=422, detail="prompt.user_template не может быть пустым")


@router.get("", response_model=PromptListResponse, summary="Список промптов с фильтрацией")
def list_prompts(
    form: str | None = Query(default=None),
    style: str | None = Query(default=None),
    sphere: str | None = Query(default=None),
    length: str | None = Query(default=None),
    q: str | None = Query(default=None, description="Поиск по всем полям промпта"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    conn: sqlite3.Connection = Depends(get_conn),
) -> PromptListResponse:
    items, total = db.list_prompts(
        conn,
        form=form,
        style=style,
        sphere=sphere,
        length=length,
        q=q,
        limit=limit,
        offset=offset,
    )
    return PromptListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/{prompt_id}", summary="Получить промпт по id")
def get_prompt(prompt_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    entry = db.get_prompt(conn, prompt_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"промпт не найден: {prompt_id}")
    return entry


@router.post("", response_model=PromptEntry, status_code=201, summary="Добавить промпт")
def create_prompt(
    entry: PromptEntry,
    conn: sqlite3.Connection = Depends(get_conn),
    taxonomy: dict[str, Any] = Depends(get_taxonomy),
) -> dict[str, Any]:
    _validate_entry(entry, taxonomy)
    if db.get_prompt(conn, entry.id) is not None:
        raise HTTPException(status_code=409, detail=f"промпт уже существует: {entry.id}")
    payload = entry.model_dump(mode="json")
    try:
        db.create_prompt(conn, payload)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail=f"промпт уже существует: {entry.id}") from exc
    return payload


@router.put("/{prompt_id}", response_model=PromptEntry, summary="Обновить промпт")
def update_prompt(
    prompt_id: str,
    entry: PromptEntry,
    conn: sqlite3.Connection = Depends(get_conn),
    taxonomy: dict[str, Any] = Depends(get_taxonomy),
) -> dict[str, Any]:
    if prompt_id != entry.id:
        raise HTTPException(status_code=422, detail="id в пути и в теле запроса не совпадают")
    _validate_entry(entry, taxonomy)
    payload = entry.model_dump(mode="json")
    if not db.update_prompt(conn, payload):
        raise HTTPException(status_code=404, detail=f"промпт не найден: {prompt_id}")
    return payload


@router.delete("/{prompt_id}", status_code=204, summary="Удалить промпт")
def delete_prompt(prompt_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> Response:
    if not db.delete_prompt(conn, prompt_id):
        raise HTTPException(status_code=404, detail=f"промпт не найден: {prompt_id}")
    return Response(status_code=204)
