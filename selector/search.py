import json
from llm.llm_module.prompt_runner import load_prompts
from .schemas import FIELDS, validate_params


def find_exact_prompt(
        params: dict,
        prompts: dict | None= None
) -> dict:
    """Ищет промпт с полным совпадением параметров"""

    params = validate_params(params)

    if prompts is None:
        prompts = load_prompts()

    for entry in prompts.values():
        meta = entry["meta"]

        if all(
            meta.get(field) == params[field]
            for field in FIELDS
        ):
            return entry
    
    return None

def find_candidates(
        params: dict,
        prompts: dict | None = None
) -> list[dict]:
    """Возвразает промпты с подходяшей формой"""

    params = validate_params(params)

    if prompts is None:
        prompts = load_prompts()
    
    candidates = []

    for entry in prompts.values():
        meta = entry["meta"]

        if meta["form"] == params["form"]:
            candidates.append(entry)
    
    return candidates

if __name__ == "__main__":
    params = {
    "form": "report",
    "style": "official",
    "sphere": "education",
    "length": "standard"
}

    prompts = load_prompts()

    print("Всего промптов:", len(prompts))

    exact = find_exact_prompt(params, prompts)

    if exact is not None:
        print("Точное совпадение:", exact["id"])
    else:
        print("Точное совпадение не найдено")
    
    candidates = find_candidates(params, prompts)

    print("Количество кандидатов:", len(candidates))

    for entry in candidates:
        print("-", entry["id"])