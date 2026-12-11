from __future__ import annotations

import re
from dataclasses import dataclass, field

_FENCE = re.compile(r"^\s*```[^\n]*\n(.*?)\n\s*```\s*$", re.DOTALL)
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]*", re.MULTILINE)
_BOLD = re.compile(r"(\*\*|__)(.+?)\1", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_PREAMBLE = re.compile(
    r"^(?:конечно[!,.]?\s*)?(?:вот|ниже|готовый|готовый текст|ваш|ваше)[^\n:]{0,80}:\s*\n+",
    re.IGNORECASE,
)
_MULTI_BLANK = re.compile(r"\n{3,}")


@dataclass
class CleanedText:
    text: str
    changed: list[str] = field(default_factory=list)

    @property
    def words(self) -> int:
        return len(re.findall(r"[A-Za-zА-Яа-яЁё0-9-]+", self.text))

    @property
    def chars(self) -> int:
        return len(self.text)


def clean_output(text: str) -> CleanedText:
    """Постобработка ответа модели.

    Убирает типичные артефакты малых моделей: markdown-обёртки, заголовки,
    вступления вроде «Вот ваш документ:» и лишние пустые строки.
    Смысл текста не меняется.
    """
    result = (text or "").strip()
    changed: list[str] = []

    # Вступление и markdown-обёртка могут идти в любом порядке.
    for _ in range(2):
        before = result

        new_result = _PREAMBLE.sub("", result, count=1)
        if new_result != result:
            result = new_result.lstrip()
            if "вступление" not in changed:
                changed.append("вступление")

        fenced = _FENCE.match(result)
        if fenced:
            result = fenced.group(1).strip()
            if "markdown-обёртка" not in changed:
                changed.append("markdown-обёртка")

        if result == before:
            break

    if _HEADING.search(result):
        result = _HEADING.sub("", result)
        changed.append("markdown-заголовки")

    if _BOLD.search(result):
        result = _BOLD.sub(r"\2", result)
        changed.append("markdown-выделение")

    if _INLINE_CODE.search(result):
        result = _INLINE_CODE.sub(r"\1", result)
        changed.append("markdown-код")

    lines = [line.rstrip() for line in result.splitlines()]
    normalized = "\n".join(lines).strip()
    normalized = _MULTI_BLANK.sub("\n\n", normalized)
    if normalized != result:
        changed.append("лишние пробелы и пустые строки")
    result = normalized

    return CleanedText(text=result, changed=changed)
