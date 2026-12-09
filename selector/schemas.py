import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

TAXONOMY_PATH = (
    PROJECT_ROOT / "prompts" / "data" / "taxonomy.json"
)

FIELDS = ("form", "style", "sphere", "length")

def load_taxonomy():
    """Подгружает таксономию документов из файла taxonomy.json"""
    with TAXONOMY_PATH.open(encoding="utf-8") as file:
        return json.load(file)
    
def get_allowed_values() -> dict:
    """Возвразает допустимые значения параметров"""
    taxonomy = load_taxonomy()

    return {
        "form": [item["id"] for item in taxonomy["forms"]],
        "style": [item["id"] for item in taxonomy["styles"]],
        "sphere": [item["id"] for item in taxonomy["spheres"]],
        "length": [item["id"] for item in taxonomy["lengths"]],
    }

def validate_params(params: dict) -> dict:
    """Проверяет параметры документа"""
    if not isinstance(params, dict):
        raise ValueError("Параметры должны быть словарем")
    
    allowed = get_allowed_values()
    taxonomy = load_taxonomy()

    result = {}
    for field in FIELDS:
        value = params.get(field)
        
        if not isinstance(value, str):
            raise ValueError(
                f"Параметр '{field}' должен быть строкой"
            )
        
        value = value.strip().lower()

        if value not in allowed[field]:
            raise ValueError(
                f"Недопустимое значение параметра '{field}': '{value}'. "
                f"Допустимые значения: {allowed[field]}"
            )
        
        result[field] = value

    form = next(
        item for item in taxonomy["forms"]
        if item["id"] == result["form"]
    )

    if result["style"] not in form["styles_allowed"]:
        raise ValueError(
            f"Недопустимое сочетание формы '{result['form']}' и стиля '{result['style']}'. "
        )
    
    return result

def apply_manual_settings(
        classified: dict,
        manual: dict | None = None
):
    """Применяет ручные настройки пользователя"""

    result = classified.copy()
    
    if manual is not None:
        for field, value in manual.items():
            if field not in FIELDS:
                raise ValueError(
                    f"Неизвестный параметр {field}"
                )
            if value is not None:
                result[field] = value
    return validate_params(result)

if __name__ == "__main__":
    params = {
        "form": "letter",
        "style": "neutral",
        "sphere": "it",
        "length": "standard"
    }

    manual = {
        "style": "official",
        "length": "short"
    }

    result = apply_manual_settings(params, manual)

    print(json.dumps(
    result,
    indent=4,
    ensure_ascii=False
    ))