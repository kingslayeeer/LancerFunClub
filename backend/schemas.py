from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PromptMeta(BaseModel):
    model_config = ConfigDict(extra="allow")

    form: str
    style: str
    sphere: str
    length: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    few_shot_count: int | None = None
    model_hint: str | None = None
    use_when: str | None = None


class PromptContent(BaseModel):
    model_config = ConfigDict(extra="allow")

    system: str
    user_template: str
    few_shot: list[dict[str, Any]] = Field(default_factory=list)


class PromptEntry(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=3, max_length=120, pattern=r"^[a-z0-9_]+$")
    version: str = "1.0"
    meta: PromptMeta
    prompt: PromptContent
    constraints: dict[str, Any] = Field(default_factory=dict)
    output_format: dict[str, Any] = Field(default_factory=dict)


class PromptListResponse(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class GenerateRequest(BaseModel):
    task: str = Field(min_length=1, max_length=8000, description="Что нужно сделать: описание задачи")
    draft: str | None = Field(default=None, max_length=20000, description="Необязательный черновик текста")
    form: str = Field(default="auto", description="Форма документа или auto")
    style: str = Field(default="auto", description="Стиль документа или auto")
    sphere: str = Field(default="auto", description="Сфера документа или auto")
    length: str = Field(default="auto", description="Объём документа или auto")
    prompt_id: str | None = Field(default=None, description="Явно выбранный промпт (приоритет над автоопределением)")
    fields: dict[str, str] = Field(
        default_factory=dict,
        description="Значения плейсхолдеров: recipient, organization, deadline, amount и т.д.",
    )


class EditRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000, description="Текст на редактирование")
    style: str = Field(default="neutral", description="official | neutral | friendly")
    length: str = Field(default="standard", description="short | standard | long")


class GenerationStats(BaseModel):
    model: str
    seconds: float
    prompt_tokens: int = 0
    output_tokens: int = 0
    tokens_per_second: float = 0.0


class PostprocessInfo(BaseModel):
    changed: list[str] = Field(default_factory=list)
    words: int
    chars: int


class SelectionInfo(BaseModel):
    """Как был выбран промпт (модуль участника 5 или резервная эвристика)."""

    method: str = Field(description="exact | ranked | fallback | heuristic | prompt_id")
    score: int | None = None
    alternatives: list[dict[str, Any]] = Field(default_factory=list)
    relaxed: list[str] = Field(default_factory=list)


class GenerateResponse(BaseModel):
    text: str
    prompt_id: str
    prompt_meta: dict[str, Any]
    params: dict[str, str]
    sources: dict[str, str]
    selection: SelectionInfo | None = None
    generation: GenerationStats
    postprocess: PostprocessInfo
    history_id: int | None = None


class EditResponse(BaseModel):
    text: str
    prompt_id: str
    params: dict[str, str]
    sources: dict[str, str]
    generation: GenerationStats
    postprocess: PostprocessInfo
    history_id: int | None = None


class HistoryItem(BaseModel):
    id: int
    created_at: str
    endpoint: str
    prompt_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    duration_s: float
    output_tokens: int | None = None
    tokens_per_second: float | None = None
    success: bool
    error: str | None = None
    content: dict[str, Any] | None = None


class DeleteResult(BaseModel):
    deleted: int
