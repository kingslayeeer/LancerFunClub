from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS prompts (
    id          TEXT PRIMARY KEY,
    form        TEXT NOT NULL,
    style       TEXT NOT NULL,
    sphere      TEXT NOT NULL,
    length      TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    data        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_prompts_axes
    ON prompts (form, style, sphere, length);

CREATE TABLE IF NOT EXISTS history (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at        TEXT NOT NULL,
    endpoint          TEXT NOT NULL,
    prompt_id         TEXT,
    params            TEXT NOT NULL DEFAULT '{}',
    duration_s        REAL NOT NULL DEFAULT 0,
    output_tokens     INTEGER,
    tokens_per_second REAL,
    success           INTEGER NOT NULL DEFAULT 1,
    error             TEXT,
    content           TEXT
);

CREATE INDEX IF NOT EXISTS idx_history_created_at
    ON history (created_at);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Открыть соединение. Одно соединение = один HTTP-запрос."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def init_db(db_path: str | Path, prompts: Iterable[dict[str, Any]] | None = None) -> None:
    """Создать схему и добавить промпты, которых ещё нет в базе.

    Существующие записи не перезаписываются: правки через API сохраняются
    при рестарте. Новые промпты из prompts.json добавляются автоматически.
    """
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        if prompts:
            existing = {row["id"] for row in conn.execute("SELECT id FROM prompts")}
            missing = [entry for entry in prompts if entry.get("id") not in existing]
            if missing:
                seed_prompts(conn, missing)
    finally:
        conn.close()


def _entry_values(entry: dict[str, Any]) -> tuple[Any, ...]:
    meta = entry.get("meta") or {}
    now = utcnow()
    return (
        entry["id"],
        str(meta.get("form") or ""),
        str(meta.get("style") or ""),
        str(meta.get("sphere") or ""),
        str(meta.get("length") or ""),
        str(meta.get("description") or ""),
        _json(entry),
        now,
        now,
    )


def seed_prompts(conn: sqlite3.Connection, entries: Iterable[dict[str, Any]]) -> int:
    count = 0
    for entry in entries:
        conn.execute(
            """
            INSERT OR IGNORE INTO prompts
                (id, form, style, sphere, length, description, data, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            _entry_values(entry),
        )
        count += 1
    conn.commit()
    return count


def _row_to_entry(row: sqlite3.Row) -> dict[str, Any]:
    return _loads(row["data"], {})


def list_prompts(
    conn: sqlite3.Connection,
    *,
    form: str | None = None,
    style: str | None = None,
    sphere: str | None = None,
    length: str | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    where: list[str] = []
    args: list[Any] = []
    for column, value in (("form", form), ("style", style), ("sphere", sphere), ("length", length)):
        if value:
            where.append(f"{column} = ?")
            args.append(value)

    sql = "SELECT data FROM prompts"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id"

    entries = [_row_to_entry(row) for row in conn.execute(sql, args)]

    if q:
        needle = q.strip().casefold()
        if needle:
            entries = [entry for entry in entries if needle in _json(entry).casefold()]

    total = len(entries)
    return entries[offset : offset + limit], total


def get_prompt(conn: sqlite3.Connection, prompt_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT data FROM prompts WHERE id = ?", (prompt_id,)).fetchone()
    return _row_to_entry(row) if row else None


def create_prompt(conn: sqlite3.Connection, entry: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO prompts
            (id, form, style, sphere, length, description, data, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        _entry_values(entry),
    )
    conn.commit()


def update_prompt(conn: sqlite3.Connection, entry: dict[str, Any]) -> bool:
    meta = entry.get("meta") or {}
    cur = conn.execute(
        """
        UPDATE prompts
           SET form = ?, style = ?, sphere = ?, length = ?, description = ?,
               data = ?, updated_at = ?
         WHERE id = ?
        """,
        (
            str(meta.get("form") or ""),
            str(meta.get("style") or ""),
            str(meta.get("sphere") or ""),
            str(meta.get("length") or ""),
            str(meta.get("description") or ""),
            _json(entry),
            utcnow(),
            entry["id"],
        ),
    )
    conn.commit()
    return cur.rowcount > 0


def delete_prompt(conn: sqlite3.Connection, prompt_id: str) -> bool:
    cur = conn.execute("DELETE FROM prompts WHERE id = ?", (prompt_id,))
    conn.commit()
    return cur.rowcount > 0


def add_history(
    conn: sqlite3.Connection,
    *,
    endpoint: str,
    prompt_id: str | None,
    params: dict[str, Any],
    duration_s: float,
    output_tokens: int | None = None,
    tokens_per_second: float | None = None,
    success: bool = True,
    error: str | None = None,
    content: dict[str, Any] | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO history
            (created_at, endpoint, prompt_id, params, duration_s, output_tokens,
             tokens_per_second, success, error, content)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            utcnow(),
            endpoint,
            prompt_id,
            _json(params),
            float(duration_s),
            output_tokens,
            tokens_per_second,
            1 if success else 0,
            error,
            _json(content) if content is not None else None,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def list_history(conn: sqlite3.Connection, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, created_at, endpoint, prompt_id, params, duration_s,
               output_tokens, tokens_per_second, success, error, content
          FROM history
         ORDER BY id DESC
         LIMIT ? OFFSET ?
        """,
        (limit, offset),
    ).fetchall()
    result = []
    for row in rows:
        result.append(
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "endpoint": row["endpoint"],
                "prompt_id": row["prompt_id"],
                "params": _loads(row["params"], {}),
                "duration_s": row["duration_s"],
                "output_tokens": row["output_tokens"],
                "tokens_per_second": row["tokens_per_second"],
                "success": bool(row["success"]),
                "error": row["error"],
                "content": _loads(row["content"], None),
            }
        )
    return result


def clear_history(conn: sqlite3.Connection) -> int:
    cur = conn.execute("DELETE FROM history")
    conn.commit()
    return int(cur.rowcount)
