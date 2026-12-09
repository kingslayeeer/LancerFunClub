import json
from unittest import result

from llm.llm_module.generator import LLMGenerator

from .schemas import (
    load_taxonomy,
    apply_manual_settings
)

class ClassificationError(Exception):
    """Ошибка классификации запроса"""
    pass

def build_system_prompt() -> str:
    """Формирует инструкцию для классификатора."""

    taxonomy = load_taxonomy()

    sections = {
        "form": "forms",
        "style": "styles",
        "sphere": "spheres",
        "length": "lengths"
    }

    lines = []

    for field, section in sections.items():
        lines.append(f"\n{field}:")

        for item in taxonomy[section]:
            lines.append(
                f'- {item["id"]}: {item["label"]}'
            )

            if field == "form":
                styles = ", ".join(item["styles_allowed"])
                lengths = ", ".join(item["typical_lengths"])

                lines.append(
                    f"  Стили: {styles}. "
                    f"Типичные объёмы: {lengths}."
                )

    categories = "\n".join(lines)

    return f"""
Ты классификатор деловых документов.
Не составляй документы. Определяй их параметры.

Допустимые категории:
{categories}

Правила:
1. Используй только английские идентификаторы.
2. Определяй форму по назначению документа.
3. Учитывай допустимые стили выбранной формы.
4. Отпуск, увольнение, приём на работу относятся к hr.
5. Если сфера неизвестна, используй general.
6. Краткий объём — short.
7. Обычный объём — standard.
8. Подробный или развёрнутый объём — long.
9. Если объём не указан, учитывай типичный объём формы.
10. Возвращай только JSON с четырьмя параметрами.

Примеры:

Запрос: Краткое заявление об увольнении.
Ответ:
{{"form":"application","style":"official","sphere":"hr","length":"short"}}

Запрос: Подробный нейтральный отчёт о разработке ПО.
Ответ:
{{"form":"report","style":"neutral","sphere":"it","length":"long"}}

Запрос: Официальное письмо о задолженности обычного объёма.
Ответ:
{{"form":"letter","style":"official","sphere":"finance","length":"standard"}}

Запрос: Краткая нейтральная служебная записка.
Ответ:
{{"form":"memo","style":"neutral","sphere":"general","length":"short"}}

Классифицируй следующий запрос по аналогии.
""".strip()

def parse_response(text: str) -> dict:
    """Извлекает json из ответа модели"""

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1 or end < start:
        raise ClassificationError(
            "Модель не вернула json"
        )
    
    try:
        result = json.loads(text[start:end + 1])
    except json.JSONDecodeError as error:
        raise ClassificationError(
            "Модель вернула некорректный json"
        ) from error
    
    if not isinstance(result, dict):
        raise ClassificationError(
            "Ответ модели должен быть словарем"
        )
    
    return result

def classify_request(
        query: str,
        manual: dict | None = None,
        llm: LLMGenerator | None = None
) -> dict:
    """Классифичирует пользовательский запрос"""
    
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Запрос не должден быть пустым")
    
    if llm is None:
        llm = LLMGenerator()

    system_prompt = build_system_prompt()

    full_prompt = (
        f"{system_prompt}\n\n"
        f"Запрос для классификации:\n"
        f"{query}\n\n"
        f"Верни только json с четырьмя параметрами"
    )

    result = llm.generate(
        prompt = full_prompt,
        system = system_prompt,
        preset = "classify"
    )

    params = parse_response(result.text)

    try:
        return apply_manual_settings(params, manual)
    except ValueError as error:
        raise ClassificationError(
            f"Некоторые параметры: {error}"
        ) from error
    
if __name__ == "__main__":
    query = input("Введите запрос: ")

    result = classify_request(query)

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=4
    ))