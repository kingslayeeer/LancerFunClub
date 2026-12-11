from __future__ import annotations

from backend.text_processing import clean_output


def test_clean_markdown_and_preamble():
    raw = "Вот ваш документ:\n\n```text\n**Уважаемый Иван Иванович!**\n\n## Заголовок\n\nТекст письма.\n```\n"
    cleaned = clean_output(raw)

    assert cleaned.text == "Уважаемый Иван Иванович!\n\nЗаголовок\n\nТекст письма."
    assert "markdown-обёртка" in cleaned.changed
    assert "вступление" in cleaned.changed
    assert "markdown-заголовки" in cleaned.changed
    assert "markdown-выделение" in cleaned.changed


def test_clean_keeps_clean_text():
    text = "Уважаемый Иван Иванович!\n\nПришлите отчёт до пятницы.\n\nС уважением,\n[ФИО]"
    cleaned = clean_output(text)
    assert cleaned.text == text
    assert cleaned.changed == []
    assert cleaned.words > 0
    assert cleaned.chars == len(text)


def test_clean_collapses_blank_lines_and_inline_code():
    cleaned = clean_output("Текст `код`\n\n\n\nЕщё текст")
    assert "`" not in cleaned.text
    assert "\n\n\n" not in cleaned.text
    assert "лишние пробелы и пустые строки" in cleaned.changed
