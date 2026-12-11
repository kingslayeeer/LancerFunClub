from __future__ import annotations

import time

from llm.llm_module import GenerationResult

DEMO_TEXT = (
    "Вот ваш документ:\n\n"
    "**Демонстрационный документ.** Локальная модель не используется "
    "(включён режим APP_FAKE_LLM).\n\n"
    "Этот текст нужен, чтобы проверить сквозной сценарий backend → выбор промпта "
    "→ генерация → постобработка без запущенной Ollama.\n\n"
    "С уважением,\n[ДОЛЖНОСТЬ]\n[ФИО]"
)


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
