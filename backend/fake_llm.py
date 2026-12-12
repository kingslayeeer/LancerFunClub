from __future__ import annotations

import json
import time

from llm.llm_module import GenerationResult

from .heuristic_selector import AXES, DEFAULTS, detect_params

DEMO_TEXT = (
    "Вот ваш документ:\n\n"
    "**Демонстрационный документ.** Локальная модель не используется "
    "(включён режим APP_FAKE_LLM).\n\n"
    "Этот текст нужен, чтобы проверить сквозной сценарий backend → выбор промпта "
    "→ генерация → постобработка без запущенной Ollama.\n\n"
    "С уважением,\n[ДОЛЖНОСТЬ]\n[ФИО]"
)

CLASSIFY_MARKER = "Запрос для классификации:\n"
CLASSIFY_END = "\n\nВерни только json"


def extract_classification_query(prompt: str) -> str:
    """Достать запрос из промпта классификатора участника 5."""
    if CLASSIFY_MARKER not in prompt:
        return prompt
    rest = prompt.split(CLASSIFY_MARKER, 1)[1]
    return rest.split(CLASSIFY_END, 1)[0].strip()


def classify_query(query: str) -> dict[str, str]:
    """Демо-классификация без модели: эвристики backend + валидация таксономии."""
    taxonomy = None
    try:
        from selector.schemas import load_taxonomy

        taxonomy = load_taxonomy()
    except Exception:  # noqa: BLE001 — демо-режим не должен падать из-за таксономии
        taxonomy = None

    detected = detect_params(query, taxonomy)
    params = {axis: str(detected.get(axis) or DEFAULTS[axis]) for axis in AXES}

    if taxonomy:
        allowed_lengths = {item["id"] for item in taxonomy.get("lengths", [])}
        allowed_spheres = {item["id"] for item in taxonomy.get("spheres", [])}
        if params["length"] not in allowed_lengths:
            params["length"] = DEFAULTS["length"]
        if params["sphere"] not in allowed_spheres:
            params["sphere"] = DEFAULTS["sphere"]

        form = next(
            (item for item in taxonomy.get("forms", []) if item.get("id") == params["form"]),
            None,
        )
        if form and params["style"] not in form.get("styles_allowed", []):
            params["style"] = form["styles_allowed"][0]

    return params


class FakeLLM:
    """Детерминированная заглушка LLM для демо и тестов backend."""

    def __init__(self, model: str = "fake-demo", text: str = DEMO_TEXT):
        self.model = model
        self.text = text
        self.calls: list[dict] = []

    def is_available(self) -> bool:
        return True

    def generate(self, prompt, system=None, preset="document", examples=None, **overrides):
        started = time.perf_counter()

        if preset == "classify":
            # Модуль участника 5 ждёт JSON с параметрами документа.
            params = classify_query(extract_classification_query(str(prompt)))
            text = json.dumps(params, ensure_ascii=False)
            return GenerationResult(
                text=text,
                model=self.model,
                seconds=time.perf_counter() - started,
                prompt_tokens=len(str(prompt).split()),
                output_tokens=len(text.split()),
            )

        self.calls.append(
            {
                "prompt": prompt,
                "system": system,
                "preset": preset,
                "examples": examples or [],
                "overrides": overrides,
            }
        )
        seconds = time.perf_counter() - started
        return GenerationResult(
            text=self.text,
            model=self.model,
            seconds=seconds,
            prompt_tokens=len(str(prompt).split()),
            output_tokens=len(self.text.split()),
        )
