"""Точка входа для `uvicorn app:app`.

Вся логика лежит в пакете `backend`, чтобы тесты могли импортировать
фабрику `create_app()` без создания рабочей БД.
"""

from backend.main import create_app

app = create_app()

__all__ = ["app"]
