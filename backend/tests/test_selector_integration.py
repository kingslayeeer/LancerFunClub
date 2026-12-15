from __future__ import annotations

import json

from llm.llm_module import GenerationResult, LLMError

from backend.selector import select_prompt

from .conftest import PROMPTS_FILE, TAXONOMY_FILE

PROMPTS = json.loads(PROMPTS_FILE.read_text(encoding="utf-8"))["prompts"]
TAXONOMY = json.loads(TAXONOMY_FILE.read_text(encoding="utf-8"))


class ClassifyingLLM:
    """LLM, который отвечает JSON на classify и текстом на генерацию."""

    def __init__(self, params: dict[str, str]):
        self.params = params
        self.presets: list[str] = []

    def generate(self, prompt, system=None, preset="document", examples=None, **overrides):
        self.presets.append(preset)
        text = json.dumps(self.params, ensure_ascii=False) if preset == "classify" else "Готовый документ."
        return GenerationResult(
            text=text,
            model="classifier-test",
            seconds=0.01,
            prompt_tokens=10,
            output_tokens=5,
        )


class BrokenClassifierLLM:
    """Модель, у которой падает именно классификация."""

    def generate(self, prompt, system=None, preset="document", examples=None, **overrides):
        if preset == "classify":
            raise LLMError("классификатор недоступен")
        return GenerationResult(text="Готовый документ.", model="broken", seconds=0.01)


def test_uses_participant_selector_exact_match():
    llm = ClassifyingLLM(
        {"form": "letter", "style": "official", "sphere": "finance", "length": "standard"}
    )

    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        text="Официальное письмо контрагенту о задолженности",
        llm=llm,
    )

    assert selection.entry["id"] == "letter_official_finance_standard"
    assert selection.method == "exact"
    assert selection.score == 100
    assert selection.sources == {
        "form": "auto",
        "style": "auto",
        "sphere": "auto",
        "length": "auto",
    }
    assert "classify" in llm.presets


def test_manual_parameter_has_priority_over_classification():
    llm = ClassifyingLLM(
        {"form": "letter", "style": "neutral", "sphere": "general", "length": "short"}
    )

    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        sphere="it",
        text="Короткое письмо коллеге",
        llm=llm,
    )

    assert selection.entry["id"] == "letter_friendly_it_short"
    assert selection.params["sphere"] == "it"
    assert selection.sources["sphere"] == "explicit"
    assert selection.method == "ranked"


def test_all_explicit_parameters_skip_llm_classification():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        form="letter",
        style="official",
        sphere="finance",
        length="standard",
    )

    assert selection.entry["id"] == "letter_official_finance_standard"
    assert selection.method == "exact"
    assert selection.score == 100
    assert set(selection.sources.values()) == {"explicit"}


def test_selector_falls_back_to_heuristics_when_classifier_fails():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        text="Короткое дружелюбное письмо коллеге в ИТ-команде про ревью кода",
        llm=BrokenClassifierLLM(),
    )

    assert selection.entry["id"] == "letter_friendly_it_short"
    assert selection.method == "heuristic"


def test_selector_uses_generated_fallback_prompt_when_combination_missing():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        form="commercial_offer",
        style="neutral",
        sphere="education",
        length="long",
    )

    assert selection.method == "fallback"
    assert selection.entry["id"] == "fallback_commercial_offer_neutral_education_long"
    assert selection.params == {
        "form": "commercial_offer",
        "style": "neutral",
        "sphere": "education",
        "length": "long",
    }
    assert selection.entry["prompt"]["user_template"].endswith("{{body}}")


def test_prompt_id_override_bypasses_selector():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        prompt_id="memo_official_it_short",
    )

    assert selection.entry["id"] == "memo_official_it_short"
    assert selection.method == "prompt_id"
    assert set(selection.sources.values()) == {"prompt_id"}


def test_generate_reports_selection_method(client):
    response = client.post(
        "/generate",
        json={"task": "Короткое дружелюбное письмо коллеге в ИТ-команде про ревью кода"},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["prompt_id"] == "letter_friendly_it_short"
    assert data["selection"]["method"] in {"exact", "ranked"}
    assert data["selection"]["score"] >= 70


def test_generate_reports_prompt_id_override(client):
    response = client.post(
        "/generate",
        json={"task": "Любой текст", "prompt_id": "memo_official_it_short"},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["selection"]["method"] == "prompt_id"
    assert set(data["sources"].values()) == {"prompt_id"}


def test_generate_with_fallback_prompt(client, llm):
    response = client.post(
        "/generate",
        json={
            "task": "Коммерческое предложение для образовательного проекта",
            "form": "commercial_offer",
            "style": "neutral",
            "sphere": "education",
            "length": "long",
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["prompt_id"].startswith("fallback_")
    assert data["selection"]["method"] == "fallback"
    assert data["prompt_meta"]["description"] == "Резервный промпт"
    assert data["text"]
