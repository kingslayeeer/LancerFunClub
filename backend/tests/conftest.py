from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from llm.llm_module import GenerationResult

from backend.config import Settings
from backend.fake_llm import classify_query, extract_classification_query
from backend.main import create_app

ROOT = Path(__file__).resolve().parents[2]
PROMPTS_FILE = ROOT / "prompts" / "data" / "prompts.json"
EDITOR_FILE = ROOT / "prompts" / "editor.json"
TAXONOMY_FILE = ROOT / "prompts" / "data" / "taxonomy.json"

FAKE_TEXT = "Вот ваш документ:\n\n**Тестовый текст.**\n\n## Итог\n\nПришлите отчёт до пятницы."


class FakeLLM:
    def __init__(self, text: str = FAKE_TEXT, model: str = "fake-test"):
        self.text = text
        self.model = model
        self.calls: list[dict[str, Any]] = []

    def is_available(self) -> bool:
        return True

    def generate(self, prompt, system=None, preset="document", examples=None, **overrides):
        if preset == "classify":
            params = classify_query(extract_classification_query(str(prompt)))
            return GenerationResult(
                text=json.dumps(params, ensure_ascii=False),
                model=self.model,
                seconds=0.01,
                prompt_tokens=len(str(prompt).split()),
                output_tokens=4,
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
        return GenerationResult(
            text=self.text,
            model=self.model,
            seconds=0.01,
            prompt_tokens=12,
            output_tokens=5,
        )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return replace(
        Settings.from_env(),
        db_path=tmp_path / "app.db",
        prompts_file=PROMPTS_FILE,
        editor_file=EDITOR_FILE,
        taxonomy_file=TAXONOMY_FILE,
        log_content=False,
        fake_llm=False,
        cors_origins=(),
        llm_retries=0,
    )


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def app(settings: Settings, llm: FakeLLM):
    return create_app(settings=settings, llm_factory=lambda: llm)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def make_prompt(
    entry_id: str = "test_official_general_standard",
    *,
    form: str = "letter",
    style: str = "official",
    sphere: str = "general",
    length: str = "standard",
    description: str = "Тестовый промпт",
) -> dict[str, Any]:
    return {
        "id": entry_id,
        "version": "1.0",
        "meta": {
            "form": form,
            "style": style,
            "sphere": sphere,
            "length": length,
            "description": description,
            "tags": ["тест"],
            "few_shot_count": 0,
            "model_hint": "fake",
            "use_when": "Только для тестов",
        },
        "prompt": {
            "system": "Ты — тестовый помощник. Выведи только текст.",
            "user_template": "Тема: {{topic}}\nСуть: {{body}}\nСрок: {{deadline}}",
            "few_shot": [],
        },
        "constraints": {"must": [], "must_not": []},
        "output_format": {"type": "plain_text"},
    }
