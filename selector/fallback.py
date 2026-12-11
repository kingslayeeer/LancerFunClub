import json
from .schemas import load_taxonomy, validate_params


def build_fallback_prompt(params: dict) -> dict:
    """Создает резервный промпт на основе таксономии"""

    params = validate_params(params)
    taxonomy = load_taxonomy()

    sections = {
        "form": "forms",
        "style": "styles",
        "sphere": "spheres",
        "length": "lengths"
    }

    categories = {}

    for field, section in sections.items():
        categories[field] = next(
            item for item in taxonomy[section]
            if item["id"] == params[field]
        )

    form = categories["form"]
    style = categories["style"]
    sphere = categories["sphere"]
    length = categories["length"]

    required_blocks = ", ".join(
        block.replace("_", " ")
        for block in form["required_blocks"]
    )

    instructions = (
        f"Составь деловой документ.\n"
        f"Форма: {form['label']}.\n"
        f"Назначение: {form['description']}\n"
        f"Стиль: {style['label']}.\n"
        f"Сфера: {sphere['label']}.\n"
        f"Объём: {length['label']}.\n"
        f"Количество слов: {length['word_range']}.\n"
        f"Обязательные разделы: {required_blocks}.\n\n"
        "Не выдумывай факты, имена, даты и суммы.\n"
        "Недостающие сведения обозначай "
        "плейсхолдерами в квадратных скобках.\n"
        "Верни только готовый документ."
    )
        
    user_template = (
    instructions
    + "\n\nЗапрос пользователя:\n{{body}}"
    )

    prompt_id = "fallback_" + "_".join(
        params[field]
        for field in sections
    )

    return {
        "id": prompt_id,
        "version": "1.0",
        "meta": {
            **params,
            "description": "Резервный промпт",
            "tags": []
        },
        "prompt": {
            "system": (
                "Ты помощник по составлению "
                "деловых документов."
            ),
            "user_template": user_template,
            "few_shot": []
        },
        "constraints": {},
        "output_format": {}
    }
    
if __name__ == "__main__":
    params = {
        "form": "report",
        "style": "official",
        "sphere": "education",
        "length": "standard"
    }

    result = build_fallback_prompt(params)

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=4
    ))