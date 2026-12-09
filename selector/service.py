
import json

from llm.llm_module.prompt_runner import load_prompts

from .classifier import classify_request
from .search import find_candidates
from .ranking import rank_candidates
from .fallback import build_fallback_prompt


def select_prompt(
    query: str,
    manual: dict | None = None,
    llm=None,
    prompts: dict | None = None
) -> dict:
    """Автоматически подбирает промпт по запросу."""

    # 1. Классификация запроса
    params = classify_request(
        query,
        manual=manual,
        llm=llm
    )

    # 2. Загрузка базы промптов
    if prompts is None:
        prompts = load_prompts()

    # 3. Поиск кандидатов
    candidates = find_candidates(
        params,
        prompts
    )

    # 4. Ранжирование
    ranked = rank_candidates(
        params,
        candidates,
        manual=manual
    )

    # 5. Выбор лучшего промпта
    if ranked:
        best = ranked[0]

        if best["score"] == 100:
            method = "exact"
        else:
            method = "ranked"

        return {
            "params": params,
            "prompt_id": best["id"],
            "prompt": best["prompt"],
            "score": best["score"],
            "method": method,
            "alternatives": [
                {
                    "id": item["id"],
                    "score": item["score"]
                }
                for item in ranked[1:3]
            ]
        }

    # 6. Резервный промпт
    fallback = build_fallback_prompt(params)

    return {
        "params": params,
        "prompt_id": fallback["id"],
        "prompt": fallback,
        "score": None,
        "method": "fallback",
        "alternatives": []
    }


if __name__ == "__main__":
    query = input("Введите запрос: ")

    result = select_prompt(query)

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=4
    ))
