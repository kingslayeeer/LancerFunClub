"""HTTP smoke-проверка запущенного backend.

Запуск:
    python backend/smoke_test.py http://127.0.0.1:8000

Проверяет health, справочник, базу промптов, генерацию, редактирование,
историю и CRUD. Подходит для локальной проверки и CI после старта контейнера.
"""

from __future__ import annotations

import sys

import requests

BASE_URL = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
TIMEOUT = 60


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")
    print(f"ok - {message}")


def main() -> None:
    health = requests.get(f"{BASE_URL}/health", timeout=TIMEOUT).json()
    check(health["status"] in {"ok", "degraded"}, "health отвечает")
    print(f"     LLM available: {health['llm'].get('available')}, fake_llm={health['fake_llm']}")

    taxonomy = requests.get(f"{BASE_URL}/taxonomy", timeout=TIMEOUT).json()
    check(len(taxonomy["forms"]) == 8, "taxonomy: 8 форм")
    check(len(taxonomy["styles"]) == 3, "taxonomy: 3 стиля")
    check(len(taxonomy["lengths"]) == 3, "taxonomy: 3 объёма")

    prompts = requests.get(f"{BASE_URL}/prompts", params={"limit": 500}, timeout=TIMEOUT).json()
    check(prompts["total"] >= 15, "база промптов загружена")

    generated = requests.post(
        f"{BASE_URL}/generate",
        json={
            "task": "Уведомить контрагента о задолженности по договору поставки",
            "form": "letter",
            "style": "official",
            "sphere": "finance",
            "length": "standard",
            "fields": {"recipient": "Иванов Иван Иванович", "deadline": "5 рабочих дней"},
        },
        timeout=TIMEOUT,
    ).json()
    check(generated["prompt_id"] == "letter_official_finance_standard", "выбран нужный промпт")
    check(generated["selection"]["method"] in {"exact", "ranked"}, "селектор участника 5 выбрал промпт")
    check(bool(generated["text"].strip()), "документ сгенерирован")
    check("```" not in generated["text"], "постобработка убрала markdown-обёртку")

    auto = requests.post(
        f"{BASE_URL}/generate",
        json={"task": "Короткое дружелюбное письмо коллеге в ИТ-команде про ревью кода"},
        timeout=TIMEOUT,
    ).json()
    check(auto["prompt_id"] == "letter_friendly_it_short", "автовыбор промпта работает")
    check(auto["selection"]["method"] in {"exact", "ranked"}, "автовыбор идёт через селектор")

    fallback = requests.post(
        f"{BASE_URL}/generate",
        json={
            "task": "Коммерческое предложение для образовательного проекта",
            "form": "commercial_offer",
            "style": "neutral",
            "sphere": "education",
            "length": "long",
        },
        timeout=TIMEOUT,
    ).json()
    check(fallback["prompt_id"].startswith("fallback_"), "резервный промпт селектора работает")
    check(fallback["selection"]["method"] == "fallback", "метод fallback виден в ответе")

    edited = requests.post(
        f"{BASE_URL}/edit",
        json={
            "text": "Доводим до вашего сведения, что в целях проверки необходимы документы.",
            "style": "official",
            "length": "short",
        },
        timeout=TIMEOUT,
    ).json()
    check(edited["prompt_id"] == "editor_cleanup", "редактор отработал")
    check(bool(edited["text"].strip()), "отредактированный текст не пуст")

    history = requests.get(f"{BASE_URL}/history", timeout=TIMEOUT).json()
    check(len(history) >= 3, "история записывается")
    if not health["log_content"]:
        check(all(item["content"] is None for item in history), "контент в истории не сохраняется")

    prompt_id = "smoke_test_official_general_standard"
    entry = {
        "id": prompt_id,
        "version": "1.0",
        "meta": {
            "form": "letter",
            "style": "official",
            "sphere": "general",
            "length": "standard",
            "description": "Smoke-тест",
            "tags": ["smoke"],
        },
        "prompt": {"system": "Тестовая роль.", "user_template": "Тема: {{topic}}", "few_shot": []},
        "constraints": {},
        "output_format": {},
    }
    requests.delete(f"{BASE_URL}/prompts/{prompt_id}", timeout=TIMEOUT)
    created = requests.post(f"{BASE_URL}/prompts", json=entry, timeout=TIMEOUT)
    check(created.status_code == 201, "промпт создаётся")
    entry["meta"]["description"] = "Smoke-тест: обновлён"
    updated = requests.put(f"{BASE_URL}/prompts/{prompt_id}", json=entry, timeout=TIMEOUT)
    check(updated.status_code == 200, "промпт обновляется")
    fetched = requests.get(f"{BASE_URL}/prompts/{prompt_id}", timeout=TIMEOUT).json()
    check(fetched["meta"]["description"].startswith("Smoke-тест"), "промпт читается")
    deleted = requests.delete(f"{BASE_URL}/prompts/{prompt_id}", timeout=TIMEOUT)
    check(deleted.status_code == 204, "промпт удаляется")

    openapi = requests.get(f"{BASE_URL}/openapi.json", timeout=TIMEOUT).json()
    for path in ("/generate", "/edit", "/prompts", "/history", "/health"):
        check(path in openapi["paths"], f"OpenAPI содержит {path}")

    print("\nSMOKE OK")


if __name__ == "__main__":
    main()
