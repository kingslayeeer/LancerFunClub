"""Эвристический выбор промпта — резервный путь backend.

Основной выбор выполняет модуль участника 5 (пакет ``selector``).
Этот модуль используется, если классификатор недоступен или вернул ошибку,
а также в юнит-тестах без LLM. Контракт результата — ``Selection``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

AXES = ("form", "style", "sphere", "length")
TAXONOMY_KEYS = {"form": "forms", "style": "styles", "sphere": "spheres", "length": "lengths"}
DEFAULTS = {"form": "letter", "style": "neutral", "sphere": "general", "length": "standard"}

# Порядок ослабления явных фильтров: сначала менее значимые оси.
RELAX_ORDER = ("length", "sphere", "style", "form")

# --- словари автоопределения -------------------------------------------------
# Стемы сравниваются с началом слова: «письм» → «письмо», «письма», «письмом».

FORM_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("claim_response", ("ответ на претензи", "претензи")),
    ("protocol", ("протокол", "совещан", "собран")),
    ("commercial_offer", ("коммерческ", "оффер", "предложен")),
    ("order", ("приказ", "распоряжен")),
    ("application", ("заявлен", "отпуск", "увольнен", "перевод")),
    ("report", ("отчет", "результат", "итог")),
    ("memo", ("записк", "служебн", "докладн")),
    ("letter", ("письм", "уведомл", "напомина", "обращен")),
)

STYLE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("official", ("официальн", "уважаем", "настоящим", "прошу", "требуем", "приказ", "заявлен", "претензи", "уведомля", "распоряжен")),
    ("friendly", ("дружелюбн", "привет", "давай", "подскаж", "будет здорово", "неформальн", "тепл")),
    ("neutral", ("нейтральн", "рабоч", "сообщаем", "предлагаем", "уточняем", "партнер")),
)

SPHERE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("it", ("ит", "it", "релиз", "спринт", "бэклог", "api", "деплой", "инцидент", "микросервис", "техдолг", "ревью", "код", "разработ", "сервер", "программ", "pr")),
    ("finance", ("финанс", "оплат", "задолжен", "счет", "бюджет", "ндс", "платеж", "сверк", "фактур", "контрагент", "поставк", "денеж")),
    ("legal", ("юрид", "претензи", "иск", "суд", "арбитраж", "нпа", "гк", "договор", "правов", "спор", "ответчик", "истец")),
    ("hr", ("hr", "кадр", "сотрудник", "отпуск", "увольн", "прием", "ваканс", "резюм", "собеседован", "онбординг", "персонал", "штатн")),
    ("education", ("образован", "студент", "вуз", "деканат", "стипенд", "семестр", "учебн", "школ", "академ")),
    ("gov", ("госсектор", "государствен", "госорган", "тендер", "закупк", "бюджетн", "распоряжен", "постановлен", "регламент")),
)

LENGTH_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("short", ("кратк", "коротк", "срочн", "быстро", "тезисн", "сжато")),
    ("long", ("развернут", "подробн", "детальн", "обстоятельн", "длинн", "полно")),
    ("standard", ("стандартн", "обычн")),
)

_WORD_RE = re.compile(r"[a-zа-я0-9+#./-]+")


class PromptNotFound(LookupError):
    """В базе нет промпта, подходящего под запрос."""


@dataclass
class Selection:
    entry: dict[str, Any]
    params: dict[str, str]
    sources: dict[str, str]
    relaxed: list[str] = field(default_factory=list)
    method: str = "heuristic"
    score: int | None = None
    alternatives: list[dict[str, Any]] = field(default_factory=list)


def prompts_to_map(prompts: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Модуль участника 5 ожидает словарь ``id -> промпт``."""
    return {str(entry["id"]): entry for entry in prompts if entry.get("id")}


def _normalize(text: str) -> str:
    return (text or "").casefold().replace("ё", "е")


def _tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(_normalize(text))


def _stem_count(tokens: list[str], text: str, stems: Iterable[str]) -> int:
    count = 0
    for stem in stems:
        stem = _normalize(stem)
        if " " in stem:
            if stem in text:
                count += 1
        elif len(stem) <= 2:
            if stem in tokens or any(token.startswith(stem + "-") for token in tokens):
                count += 1
        elif any(token.startswith(stem) for token in tokens):
            count += 1
    return count


def _best_rule(text: str, tokens: list[str], rules, priority: list[str] | None = None) -> str | None:
    scores = {rule_id: _stem_count(tokens, text, stems) for rule_id, stems in rules}
    if not any(scores.values()):
        return None
    order = priority or [rule_id for rule_id, _ in rules]
    return max(order, key=lambda rule_id: (scores.get(rule_id, 0), -order.index(rule_id)))


def detect_params(text: str, taxonomy: dict[str, Any] | None = None) -> dict[str, str | None]:
    """Автоопределение параметров по тексту запроса.

    Резервная эвристика по ключевым словам: возвращает значения осей или
    ``None``, если ось не определена.
    """
    normalized = _normalize(text)
    tokens = _tokenize(text)

    sphere_priority = None
    if taxonomy:
        sphere_priority = [item["id"] for item in taxonomy.get("spheres", []) if item.get("id") != "general"]

    return {
        "form": _best_rule(normalized, tokens, FORM_RULES),
        "style": _best_rule(normalized, tokens, STYLE_RULES),
        "sphere": _best_rule(normalized, tokens, SPHERE_RULES, sphere_priority),
        "length": _best_rule(normalized, tokens, LENGTH_RULES, ["short", "long", "standard"]),
    }


def _meta(entry: dict[str, Any]) -> dict[str, Any]:
    return entry.get("meta") or {}


def _text_score(entry: dict[str, Any], tokens: list[str]) -> float:
    parts = [
        str(entry.get("id") or ""),
        str(_meta(entry).get("description") or ""),
        " ".join(str(tag) for tag in _meta(entry).get("tags") or []),
        str(_meta(entry).get("use_when") or ""),
    ]
    haystack = _normalize(" ".join(parts))
    prefixes = {token[:6] for token in tokens if len(token) >= 6}
    overlap = sum(1 for prefix in prefixes if prefix in haystack)
    return min(overlap, 5) * 0.5


def _score(entry: dict[str, Any], params: dict[str, str], tokens: list[str]) -> float:
    meta = _meta(entry)
    weights = {"form": 4.0, "style": 3.0, "sphere": 2.0, "length": 1.0}
    score = sum(weight for axis, weight in weights.items() if meta.get(axis) == params[axis])
    return score + _text_score(entry, tokens)


def _normalize_choice(value: str | None) -> str:
    value = (value or "auto").strip()
    return "auto" if not value or value.casefold() == "auto" else value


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
) -> Selection:
    """Выбрать промпт: явный id → явные параметры → автоопределение → фильтры.

    Явные параметры пользователя имеют приоритет. Если точной комбинации нет,
    фильтры ослабляются, а причина видна в ``relaxed``.
    """
    if not prompts:
        raise PromptNotFound("база промптов пуста")

    if prompt_id:
        for entry in prompts:
            if entry.get("id") == prompt_id:
                meta = _meta(entry)
                params = {axis: str(meta.get(axis) or DEFAULTS[axis]) for axis in AXES}
                return Selection(entry, params, {axis: "prompt_id" for axis in AXES})
        raise PromptNotFound(f"промпт не найден: {prompt_id}")

    requested = {"form": form, "style": style, "sphere": sphere, "length": length}
    explicit = {
        axis: value
        for axis, raw in requested.items()
        if (value := _normalize_choice(raw)) != "auto"
    }

    detected = detect_params(text, taxonomy)
    params: dict[str, str] = {}
    sources: dict[str, str] = {}
    for axis in AXES:
        if axis in explicit:
            params[axis] = explicit[axis]
            sources[axis] = "explicit"
        elif detected.get(axis):
            params[axis] = detected[axis]  # type: ignore[assignment]
            sources[axis] = "auto"
        else:
            params[axis] = DEFAULTS[axis]
            sources[axis] = "default"

    tokens = _tokenize(text)
    applied = {axis for axis in explicit}
    relaxed: list[str] = []

    # Пытаемся соблюсти все явные фильтры. Если комбинации нет, ослабляем
    # наименее значимую ось (length → sphere → style → form) и пробуем снова.
    candidates: list[dict[str, Any]] = []
    while True:
        candidates = [
            entry
            for entry in prompts
            if all(_meta(entry).get(axis) == explicit[axis] for axis in applied)
        ]
        if candidates or not applied:
            break
        axis = next(axis for axis in RELAX_ORDER if axis in applied)
        applied.discard(axis)
        relaxed.append(axis)

    if not candidates:
        candidates = list(prompts)

    best = max(candidates, key=lambda entry: _score(entry, params, tokens))
    best_meta = _meta(best)

    effective: dict[str, str] = {}
    effective_sources: dict[str, str] = {}
    for axis in AXES:
        value = str(best_meta.get(axis) or params[axis])
        effective[axis] = value
        if axis in explicit:
            effective_sources[axis] = "explicit" if value == explicit[axis] else "fallback"
        elif detected.get(axis):
            effective_sources[axis] = "auto" if value == detected[axis] else "fallback"
        else:
            effective_sources[axis] = "default" if value == DEFAULTS[axis] else "fallback"

    return Selection(best, effective, effective_sources, relaxed)
