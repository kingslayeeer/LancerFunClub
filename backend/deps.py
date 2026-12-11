from __future__ import annotations

import sqlite3
from typing import Any, Iterator

from fastapi import Request

from . import db
from .config import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_taxonomy(request: Request) -> dict[str, Any]:
    return request.app.state.taxonomy


def get_editor(request: Request) -> dict[str, Any]:
    return request.app.state.editor


def get_llm(request: Request):
    return request.app.state.llm_factory()


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = db.connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()
