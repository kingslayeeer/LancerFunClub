"""Выбор промпта: модуль участника 5 + резервная эвристика backend.

Основной путь — ``selector.service.select_prompt``: классификация запроса,
поиск кандидатов по форме, ранжирование по параметрам и резервный промпт.
Если классификатор недоступен (нет LLM, таймаут, некорректный JSON), backend
не падает, а использует эвристический подбор из ``backend.heuristic_selector``.

Контракт для остального backend не меняется: ``select_prompt(...) -> Selection``.
"""

from __future__ import annotations

import logging
from typing import Any

from selector.fallback import build_fallback_prompt
from selector.ranking import rank_candidates
from selector.schemas import validate_params as validate_selector_params
from selector.search import find_candidates
from selector.service import select_prompt as selector_select_prompt

from .heuristic_selector import (
    AXES,
    DEFAULTS,
    PromptNotFound,
    Selection,
    _normalize_choice,
    detect_params,
    prompts_to_map,
    select_prompt as heuristic_select_prompt,
)

logger = logging.getLogger("backend.selector")

__all__ = [
    "AXES",
    "DEFAULTS",
    "PromptNotFound",
    "Selection",
    "detect_params",
    "select_prompt",
]


def _explicit_axes(
    form: str | None,
    style: str | None,
    sphere: str | None,
    length: str | None,
) -> dict[str, str]:
    requested = {"form": form, "style": style, "sphere": sphere, "length": length}
    return {
        axis: value
        for axis, raw in requested.items()
        if (value := _normalize_choice(raw)) != "auto"
    }


def _selection_from_result(result: dict[str, Any], explicit: dict[str, str]) -> Selection:
    """Привести ответ модуля участника 5 к контракту backend."""
    entry = result.get("prompt") or {}
    selector_params = result.get("params") or {}
    meta = entry.get("meta") or {}

    params: dict[str, str] = {}
    sources: dict[str, str] = {}
    for axis in AXES:
        value = str(meta.get(axis) or selector_params.get(axis) or DEFAULTS[axis])
        params[axis] = value
        if axis in explicit:
            sources[axis] = "explicit" if value == explicit[axis] else "fallback"
        elif selector_params.get(axis):
            sources[axis] = "auto" if value == selector_params[axis] else "fallback"
        else:
            sources[axis] = "default" if value == DEFAULTS[axis] else "fallback"

    relaxed = [axis for axis in AXES if axis in explicit and params[axis] != explicit[axis]]

    return Selection(
        entry=entry,
        params=params,
        sources=sources,
        relaxed=relaxed,
        method=str(result.get("method") or "ranked"),
        score=result.get("score"),
        alternatives=list(result.get("alternatives") or []),
    )


def _select_explicit(explicit: dict[str, str], prompts: dict[str, dict[str, Any]]) -> Selection:
    """Явные параметры без вызова LLM: поиск и ранжирование участника 5."""
    params = validate_selector_params(explicit)
    candidates = find_candidates(params, prompts)
    ranked = rank_candidates(params, candidates, manual=explicit)

    if ranked:
        best = ranked[0]
        return _selection_from_result(
            {
                "params": params,
                "prompt": best["prompt"],
                "score": best["score"],
                "method": "exact" if best["score"] == 100 else "ranked",
                "alternatives": [
                    {"id": item["id"], "score": item["score"]}
                    for item in ranked[1:3]
                ],
            },
            explicit,
        )

    # Комбинации нет в базе — используем резервный промпт участника 5.
    return _selection_from_result(
        {
            "params": params,
            "prompt": build_fallback_prompt(params),
            "score": None,
            "method": "fallback",
            "alternatives": [],
        },
        explicit,
    )


def _heuristic(
    prompts: list[dict[str, Any]],
    taxonomy: dict[str, Any] | None,
    *,
    form: str | None,
    style: str | None,
    sphere: str | None,
    length: str | None,
    text: str,
) -> Selection:
    selection = heuristic_select_prompt(
        prompts,
        taxonomy,
        form=form,
        style=style,
        sphere=sphere,
        length=length,
        text=text,
    )
    selection.method = "heuristic"
    return selection


def select_prompt(
    prompts: list[dict[str, Any]],
    taxonomy: dict[str, Any] | None = None,
    *,
    prompt_id: str | None = None,
    form: str | None = "auto",
    style: str | None = "auto",
    sphere: str | None = "auto",
    length: str | None = "auto",
    text: str = "",
    llm=None,
) -> Selection:
    """Выбрать промпт: явный id → модуль участника 5 → эвристика.

    - ``prompt_id`` имеет наивысший приоритет и не требует вызова LLM.
    - Если все четыре оси заданы явно, классификация не нужна: используются
      поиск и ранжирование модуля участника 5.
    - Иначе запрос классифицируется через LLM (модуль участника 5). При ошибке
      классификации используется эвристический подбор backend.
    """
    if not prompts:
        raise PromptNotFound("база промптов пуста")

    if prompt_id:
        for entry in prompts:
            if entry.get("id") == prompt_id:
                meta = entry.get("meta") or {}
                params = {axis: str(meta.get(axis) or DEFAULTS[axis]) for axis in AXES}
                return Selection(
                    entry=entry,
                    params=params,
                    sources={axis: "prompt_id" for axis in AXES},
                    method="prompt_id",
                )
        raise PromptNotFound(f"промпт не найден: {prompt_id}")

    explicit = _explicit_axes(form, style, sphere, length)

    # Все четыре оси выбраны вручную: классификация не нужна, используются
    # поиск и ранжирование модуля участника 5 (LLM не вызывается).
    if len(explicit) == len(AXES):
        try:
            return _select_explicit(explicit, prompts_to_map(prompts))
        except (ValueError, KeyError, TypeError) as exc:
            logger.warning(
                "селектор: явные параметры не приняты (%s), использую эвристику",
                type(exc).__name__,
            )
            return _heuristic(
                prompts,
                taxonomy,
                form=form,
                style=style,
                sphere=sphere,
                length=length,
                text=text,
            )

    # Без LLM классификация невозможна — используем эвристику.
    if llm is None:
        return _heuristic(
            prompts,
            taxonomy,
            form=form,
            style=style,
            sphere=sphere,
            length=length,
            text=text,
        )

    try:
        result = selector_select_prompt(
            text,
            manual=explicit or None,
            llm=llm,
            prompts=prompts_to_map(prompts),
        )
    except Exception as exc:  # noqa: BLE001 — классификатор не должен ломать генерацию
        # В лог попадает только тип ошибки: текст запроса конфиденциальный.
        logger.warning(
            "селектор недоступен (%s), использую эвристику",
            type(exc).__name__,
        )
        return _heuristic(
            prompts,
            taxonomy,
            form=form,
            style=style,
            sphere=sphere,
            length=length,
            text=text,
        )

    return _selection_from_result(result, explicit)
