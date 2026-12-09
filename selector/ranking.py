from .schemas import FIELDS, validate_params

WEIGHTS = {
    "form": 40,
    "style": 25,
    "sphere": 25,
    "length": 10
}

MIN_SCORE = 70

def calculate_score(
        params: dict,
        entry:dict
) -> int:
    """Рассчитывает оценку соответсвия промпта"""

    meta = entry["meta"]

    score = 0

    for field, weight in WEIGHTS.items():
        if meta.get(field) == params[field]:
            score += weight
    
    return score

def is_compatible(
    params: dict,
    entry: dict,
    manual: dict | None = None
) -> bool:

    meta = entry["meta"]

    if meta["form"] != params["form"]:
        return False

    if meta["sphere"] not in (
        params["sphere"], "general"
    ):
        return False

    if manual is not None:
        for field in FIELDS:
            value = manual.get(field)

            if value is not None:
                if meta.get(field) != params[field]:
                    return False

    return True

def rank_candidates(
    params: dict,
    candidates: list[dict],
    manual: dict | None = None,
    min_score: int = MIN_SCORE
) -> list[dict]:

    params = validate_params(params)

    ranked = []

    for entry in candidates:

        if not is_compatible(params, entry, manual):
            continue

        score = calculate_score(params, entry)

        if score < min_score:
            continue

        ranked.append({
            "id": entry["id"],
            "score": score,
            "prompt": entry
        })

    ranked.sort(
        key=lambda item: (-item["score"], item["id"])
    )

    return ranked

    
def select_best(
        params: dict,
        candidates: list[dict],
        manual: dict | None = None
) -> dict | None:
    """Возвращает лучший результат рандирования"""

    ranked = rank_candidates(
        params,
        candidates,
        manual
    )

    if not ranked:
        return None
    
    return ranked[0]

if __name__ == "__main__":
    from .search import find_candidates

    params = {
        "form": "letter",
        "style": "official",
        "sphere": "finance",
        "length": "short"
    }

    candidates = find_candidates(params)

    print("Всего кандидатов:", len(candidates))

    ranked = rank_candidates(params, candidates)

    print("Подходящих кандидатов:", len(ranked))

    for item in ranked:
        print(
            item["id"],
            "-",
            item["score"],
            "баллов"
        )

        best = select_best(params, candidates)

        if best is not None:
            print("Лучший промпт", best["id"])
        else:
            print("Подходящий промпт не найден")