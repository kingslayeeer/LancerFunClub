from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import db

from .conftest import PROMPTS_FILE, make_prompt


def load_prompts() -> list[dict]:
    return json.loads(PROMPTS_FILE.read_text(encoding="utf-8"))["prompts"]


def test_init_db_seeds_prompts_and_is_idempotent(tmp_path: Path):
    path = tmp_path / "app.db"
    db.init_db(path, load_prompts())
    db.init_db(path, load_prompts())

    conn = db.connect(path)
    try:
        items, total = db.list_prompts(conn, limit=100)
        assert total == 15
        assert len(items) == 15
        assert db.get_prompt(conn, "letter_official_finance_standard") is not None
    finally:
        conn.close()


def test_reseed_does_not_overwrite_user_changes(tmp_path: Path):
    path = tmp_path / "app.db"
    prompts = load_prompts()
    db.init_db(path, prompts)

    conn = db.connect(path)
    try:
        entry = db.get_prompt(conn, "memo_official_it_short")
        entry["meta"]["description"] = "Изменено через API"
        assert db.update_prompt(conn, entry)

        custom = make_prompt(entry_id="test_custom_general_standard", style="neutral")
        db.create_prompt(conn, custom)
    finally:
        conn.close()

    # Повторный импорт из файла не должен затирать правку и удалять кастомный промпт.
    db.init_db(path, prompts)

    conn = db.connect(path)
    try:
        assert db.get_prompt(conn, "memo_official_it_short")["meta"]["description"] == "Изменено через API"
        assert db.get_prompt(conn, "test_custom_general_standard") is not None
        assert db.list_prompts(conn, limit=100)[1] == 16
    finally:
        conn.close()


def test_prompt_filters_and_search(tmp_path: Path):
    path = tmp_path / "app.db"
    db.init_db(path, load_prompts())
    conn = db.connect(path)
    try:
        items, total = db.list_prompts(conn, form="memo")
        assert total == 3
        assert {item["meta"]["form"] for item in items} == {"memo"}

        items, total = db.list_prompts(conn, q="ПРЕТЕНЗИЯ")
        assert total == 2
        assert {item["id"] for item in items} == {
            "claim_response_official_legal_long",
            "letter_official_legal_long",
        }

        items, total = db.list_prompts(conn, limit=4, offset=2)
        assert total == 15
        assert len(items) == 4
    finally:
        conn.close()


def test_prompt_crud_repository(tmp_path: Path):
    path = tmp_path / "app.db"
    db.init_db(path, load_prompts())
    conn = db.connect(path)
    try:
        entry = make_prompt(entry_id="test_neutral_general_short", style="neutral", length="short")
        db.create_prompt(conn, entry)
        assert db.get_prompt(conn, entry["id"])["meta"]["style"] == "neutral"

        entry["meta"]["description"] = "Новое"
        assert db.update_prompt(conn, entry)
        assert db.get_prompt(conn, entry["id"])["meta"]["description"] == "Новое"

        assert not db.update_prompt(conn, make_prompt(entry_id="missing_prompt"))
        assert db.delete_prompt(conn, entry["id"])
        assert not db.delete_prompt(conn, entry["id"])
    finally:
        conn.close()


def test_history_repository(tmp_path: Path):
    path = tmp_path / "app.db"
    db.init_db(path, load_prompts())
    conn = db.connect(path)
    try:
        first = db.add_history(
            conn,
            endpoint="/generate",
            prompt_id="letter_neutral_general_short",
            params={"form": "letter"},
            duration_s=1.5,
            output_tokens=42,
            tokens_per_second=28.0,
            content={"request": {"task": "тест"}},
        )
        second = db.add_history(
            conn,
            endpoint="/edit",
            prompt_id="editor_cleanup",
            params={"style": "official"},
            duration_s=0.1,
            success=False,
            error="нет сервера",
        )
        assert first != second

        history = db.list_history(conn, limit=10)
        assert [item["id"] for item in history] == [second, first]
        assert history[0]["success"] is False
        assert history[0]["error"] == "нет сервера"
        assert history[0]["content"] is None
        assert history[1]["content"]["request"]["task"] == "тест"
        assert history[1]["params"] == {"form": "letter"}

        assert db.clear_history(conn) == 2
        assert db.list_history(conn) == []
    finally:
        conn.close()
