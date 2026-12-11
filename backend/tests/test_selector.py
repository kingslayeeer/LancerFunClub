from __future__ import annotations

import json

import pytest

from backend.selector import PromptNotFound, detect_params, select_prompt

from .conftest import PROMPTS_FILE, TAXONOMY_FILE

PROMPTS = json.loads(PROMPTS_FILE.read_text(encoding="utf-8"))["prompts"]
TAXONOMY = json.loads(TAXONOMY_FILE.read_text(encoding="utf-8"))


def test_detect_params_official_finance():
    params = detect_params(
        "Нужно официальное письмо контрагенту о задолженности по договору поставки",
        TAXONOMY,
    )
    assert params["form"] == "letter"
    assert params["style"] == "official"
    assert params["sphere"] == "finance"


def test_detect_params_it_short():
    params = detect_params("Короткое дружелюбное письмо коллеге в ИТ-команде про ревью", TAXONOMY)
    assert params["form"] == "letter"
    assert params["style"] == "friendly"
    assert params["sphere"] == "it"
    assert params["length"] == "short"


@pytest.mark.parametrize(
    ("text", "form"),
    [
        ("Приказ об отпуске сотрудника", "order"),
        ("Заявление на отпуск", "application"),
        ("Служебная записка о переносе встречи", "memo"),
        ("Коммерческое предложение на ИТ-услуги", "commercial_offer"),
        ("Ответ на претензию по договору", "claim_response"),
        ("Протокол собрания команды", "protocol"),
        ("Отчёт о результатах работы за квартал", "report"),
    ],
)
def test_detect_form(text, form):
    assert detect_params(text, TAXONOMY)["form"] == form


def test_explicit_params_have_priority():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        form="letter",
        style="official",
        sphere="finance",
        length="standard",
        text="дружелюбное письмо коллеге",
    )
    assert selection.entry["id"] == "letter_official_finance_standard"
    assert selection.params["style"] == "official"
    assert selection.sources == {axis: "explicit" for axis in ("form", "style", "sphere", "length")}
    assert selection.relaxed == []


def test_auto_selection_without_hints():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        text="Ответ на претензию по договору",
    )
    assert selection.entry["id"] == "claim_response_official_legal_long"
    assert selection.sources["form"] == "auto"
    assert selection.sources["style"] == "auto"
    assert selection.sources["sphere"] == "auto"


def test_explicit_filters_are_relaxed_if_combination_missing():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        form="order",
        style="friendly",
        text="приказ",
    )
    assert selection.entry["meta"]["form"] == "order"
    assert selection.params["style"] == "official"
    assert selection.sources["style"] == "fallback"
    assert "style" in selection.relaxed


def test_prompt_id_override():
    selection = select_prompt(
        PROMPTS,
        TAXONOMY,
        prompt_id="memo_official_it_short",
        text="письмо",
    )
    assert selection.entry["id"] == "memo_official_it_short"
    assert selection.params["form"] == "memo"
    assert selection.params["sphere"] == "it"
    assert set(selection.sources.values()) == {"prompt_id"}


def test_prompt_id_not_found():
    with pytest.raises(PromptNotFound):
        select_prompt(PROMPTS, TAXONOMY, prompt_id="missing")


def test_empty_prompt_base():
    with pytest.raises(PromptNotFound):
        select_prompt([], TAXONOMY, text="письмо")
