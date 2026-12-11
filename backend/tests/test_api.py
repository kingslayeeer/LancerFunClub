from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from llm.llm_module import LLMError, LLMTimeoutError, LLMUnavailableError

from backend.main import create_app

from .conftest import FakeLLM, make_prompt


def test_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["docs"] == "/docs"


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["llm"]["available"] is True
    assert data["llm"]["model"] == "fake-test"
    assert data["fake_llm"] is False


def test_health_without_llm_check(client):
    data = client.get("/health?check_llm=false").json()
    assert data["status"] == "ok"
    assert "available" not in data["llm"]


def test_health_when_llm_unavailable(client, llm, monkeypatch):
    monkeypatch.setattr(llm, "is_available", lambda: False)
    data = client.get("/health").json()
    assert data["status"] == "degraded"
    assert data["llm"]["available"] is False


def test_taxonomy(client):
    data = client.get("/taxonomy").json()
    assert {item["id"] for item in data["forms"]} >= {"letter", "memo", "order", "report"}
    assert {item["id"] for item in data["styles"]} == {"official", "neutral", "friendly"}
    assert {item["id"] for item in data["lengths"]} == {"short", "standard", "long"}
    assert len(data["spheres"]) >= 7


def test_list_prompts(client):
    data = client.get("/prompts").json()
    assert data["total"] == 15
    assert len(data["items"]) == 15
    assert data["items"][0]["meta"]["form"]
    assert all("prompt" in item and "meta" in item for item in data["items"])


def test_list_prompts_filters(client):
    memos = client.get("/prompts?form=memo").json()
    assert memos["total"] == 3
    assert {item["meta"]["form"] for item in memos["items"]} == {"memo"}

    legal = client.get("/prompts?sphere=legal").json()
    assert legal["total"] >= 1
    assert {item["meta"]["sphere"] for item in legal["items"]} == {"legal"}

    found = client.get("/prompts?q=претензия").json()
    assert found["total"] == 2
    assert {item["id"] for item in found["items"]} == {
        "claim_response_official_legal_long",
        "letter_official_legal_long",
    }

    paged = client.get("/prompts?limit=5&offset=10").json()
    assert len(paged["items"]) == 5
    assert paged["total"] == 15


def test_get_prompt(client):
    response = client.get("/prompts/letter_official_finance_standard")
    assert response.status_code == 200
    assert response.json()["meta"]["sphere"] == "finance"
    assert client.get("/prompts/missing_prompt").status_code == 404


def test_prompt_crud(client):
    entry = make_prompt()

    created = client.post("/prompts", json=entry)
    assert created.status_code == 201, created.text
    assert created.json()["id"] == entry["id"]

    assert client.post("/prompts", json=entry).status_code == 409

    fetched = client.get(f"/prompts/{entry['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["meta"]["description"] == "Тестовый промпт"

    entry["meta"]["description"] = "Обновлённое описание"
    updated = client.put(f"/prompts/{entry['id']}", json=entry)
    assert updated.status_code == 200, updated.text
    assert client.get(f"/prompts/{entry['id']}").json()["meta"]["description"] == "Обновлённое описание"

    mismatched = client.put("/prompts/another_id", json=entry)
    assert mismatched.status_code == 422

    assert client.delete(f"/prompts/{entry['id']}").status_code == 204
    assert client.get(f"/prompts/{entry['id']}").status_code == 404
    assert client.delete(f"/prompts/{entry['id']}").status_code == 404


def test_prompt_validation(client):
    bad_meta = make_prompt()
    bad_meta["meta"]["form"] = "unknown_form"
    assert client.post("/prompts", json=bad_meta).status_code == 422

    bad_id = make_prompt(entry_id="Test_UPPER")
    assert client.post("/prompts", json=bad_id).status_code == 422

    empty_system = make_prompt()
    empty_system["prompt"]["system"] = "   "
    assert client.post("/prompts", json=empty_system).status_code == 422


def test_generate_explicit_params(client, llm):
    response = client.post(
        "/generate",
        json={
            "task": "Уведомить контрагента о задолженности по договору поставки",
            "form": "letter",
            "style": "official",
            "sphere": "finance",
            "length": "standard",
            "fields": {"recipient": "Иванов Иван Иванович", "deadline": "5 рабочих дней"},
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["prompt_id"] == "letter_official_finance_standard"
    assert data["params"] == {
        "form": "letter",
        "style": "official",
        "sphere": "finance",
        "length": "standard",
    }
    assert data["sources"] == {
        "form": "explicit",
        "style": "explicit",
        "sphere": "explicit",
        "length": "explicit",
    }
    assert "**" not in data["text"]
    assert "##" not in data["text"]
    assert not data["text"].startswith("Вот")
    assert data["postprocess"]["changed"]
    assert data["generation"]["model"] == "fake-test"
    assert data["history_id"] is not None

    assert len(llm.calls) == 1
    call = llm.calls[0]
    assert "Уведомить контрагента" in call["prompt"]
    assert "Иванов Иван Иванович" in call["prompt"]
    assert "5 рабочих дней" in call["prompt"]
    assert call["system"].startswith("Ты — корпоративный секретарь")
    assert call["examples"]
    assert call["preset"] == "document"


@pytest.mark.parametrize(
    ("task", "expected"),
    [
        ("Нужно официальное письмо контрагенту о задолженности по договору поставки", "letter_official_finance_standard"),
        ("Короткое дружелюбное письмо коллеге в ИТ-команде про ревью кода", "letter_friendly_it_short"),
        ("Приказ об отпуске сотрудника", "order_official_hr_standard"),
        ("Нужно коммерческое предложение на ИТ-услуги", "commercial_offer_neutral_it_standard"),
        ("Ответ на претензию по договору", "claim_response_official_legal_long"),
        ("Служебная записка о переносе встречи", "memo_neutral_general_short"),
    ],
)
def test_generate_auto_selection(client, task, expected):
    response = client.post("/generate", json={"task": task})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["prompt_id"] == expected
    assert data["sources"]["form"] in {"auto", "default"}


def test_generate_prompt_id_override(client):
    response = client.post(
        "/generate",
        json={"task": "Совсем другой текст", "prompt_id": "memo_official_it_short"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["prompt_id"] == "memo_official_it_short"
    assert data["params"]["form"] == "memo"
    assert set(data["sources"].values()) == {"prompt_id"}


def test_generate_uses_draft_as_body(client, llm):
    response = client.post(
        "/generate",
        json={"task": "Доработать текст", "draft": "Черновик с сутью вопроса"},
    )
    assert response.status_code == 200
    assert "Черновик с сутью вопроса" in llm.calls[0]["prompt"]


def test_generate_validation(client):
    assert client.post("/generate", json={"task": "   "}).status_code == 422
    assert client.post("/generate", json={"task": "письмо", "form": "unknown"}).status_code == 422
    assert client.post("/generate", json={"task": "письмо", "style": "unknown"}).status_code == 422
    assert client.post("/generate", json={"task": "письмо", "sphere": "unknown"}).status_code == 422
    assert client.post("/generate", json={"task": "письмо", "length": "unknown"}).status_code == 422
    assert client.post("/generate", json={"task": "письмо", "prompt_id": "missing"}).status_code == 404


@pytest.mark.parametrize(
    ("exc", "status"),
    [
        (LLMUnavailableError("нет сервера"), 503),
        (LLMTimeoutError("таймаут"), 504),
        (LLMError("модель вернула ошибку"), 502),
    ],
)
def test_generate_llm_errors(client, llm, monkeypatch, exc, status):
    def fail(*args, **kwargs):
        raise exc

    monkeypatch.setattr(llm, "generate", fail)
    response = client.post("/generate", json={"task": "Напиши письмо"})
    assert response.status_code == status
    assert str(exc) in response.json()["detail"]

    history = client.get("/history").json()
    assert history[0]["success"] is False
    assert history[0]["error"] == str(exc)
    assert history[0]["content"] is None


def test_edit(client, llm):
    response = client.post(
        "/edit",
        json={
            "text": "Доводим до вашего сведения, что в целях проверки необходимы документы.",
            "style": "official",
            "length": "short",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["prompt_id"] == "editor_cleanup"
    assert data["params"] == {"style": "official", "length": "short"}
    assert "**" not in data["text"]
    assert not data["text"].startswith("Вот")
    assert data["postprocess"]["words"] > 0

    call = llm.calls[0]
    assert call["preset"] == "edit"
    assert "официально-деловой" in call["prompt"]
    assert "Доводим до вашего сведения" in call["prompt"]
    assert call["system"].startswith("Ты — редактор деловых текстов")


def test_edit_validation(client):
    assert client.post("/edit", json={"text": "   "}).status_code == 422
    assert client.post("/edit", json={"text": "текст", "style": "auto"}).status_code == 422
    assert client.post("/edit", json={"text": "текст", "length": "auto"}).status_code == 422


def test_edit_llm_error(client, llm, monkeypatch):
    def fail(*args, **kwargs):
        raise LLMUnavailableError("нет сервера")

    monkeypatch.setattr(llm, "generate", fail)
    response = client.post("/edit", json={"text": "Текст"})
    assert response.status_code == 503
    assert client.get("/history").json()[0]["endpoint"] == "/edit"


def test_history_privacy_by_default(client):
    client.post("/generate", json={"task": "Нужно письмо"})
    history = client.get("/history").json()
    assert len(history) == 1
    assert history[0]["endpoint"] == "/generate"
    assert history[0]["prompt_id"]
    assert history[0]["success"] is True
    assert history[0]["content"] is None
    assert history[0]["params"]["form"]


def test_history_stores_content_when_enabled(settings, llm):
    settings = replace(settings, db_path=settings.db_path.with_name("content.db"), log_content=True)
    app = create_app(settings=settings, llm_factory=lambda: llm)
    with TestClient(app) as client:
        client.post("/generate", json={"task": "Нужно письмо о задолженности"})
        history = client.get("/history").json()
    content = history[0]["content"]
    assert content["request"]["task"] == "Нужно письмо о задолженности"
    assert content["output"]


def test_clear_history(client):
    client.post("/generate", json={"task": "Нужно письмо"})
    response = client.delete("/history")
    assert response.status_code == 200
    assert response.json()["deleted"] == 1
    assert client.get("/history").json() == []


def test_openapi(client):
    schema = client.get("/openapi.json").json()
    assert "/generate" in schema["paths"]
    assert "/edit" in schema["paths"]
    assert "/prompts" in schema["paths"]
    assert "/health" in schema["paths"]
