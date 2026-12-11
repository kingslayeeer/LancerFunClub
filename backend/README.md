# Backend MVP — генератор деловых документов

Участник 6. Backend на **FastAPI + SQLite**, работает полностью локально.
Тексты не уходят во внешние сервисы; по умолчанию они не сохраняются и в БД.

```
backend/
├── main.py              # create_app(): сборка приложения
├── config.py            # настройки из переменных окружения
├── schemas.py           # Pydantic-модели запросов/ответов
├── db.py                # SQLite: промпты, история запросов
├── deps.py              # зависимости FastAPI
├── selector.py          # выбор промпта (заглушка модуля участника 5)
├── text_processing.py   # постобработка ответа модели
├── fake_llm.py          # демо-заглушка LLM (APP_FAKE_LLM=1)
├── routers/
│   ├── generation.py    # /generate, /edit, /history
│   └── prompts.py       # CRUD /prompts
└── tests/               # pytest
```

## Что реализовано

- `POST /generate` — сквозной пайплайн:
  запрос → выбор промпта → подстановка плейсхолдеров → локальная LLM → постобработка.
  Явные параметры (`form`, `style`, `sphere`, `length`, `prompt_id`) имеют приоритет
  над автоопределением.
- `POST /edit` — промпт-редактор из `prompts/editor.json`.
- `GET /prompts` — фильтрация по форме/стилю/сфере/объёму и полнотекстовый поиск.
- `GET /prompts/{id}`, `POST /prompts`, `PUT /prompts/{id}`, `DELETE /prompts/{id}` — CRUD.
- `GET /taxonomy` — классификатор параметров для интерфейса.
- `GET /health` — состояние backend и доступность модели.
- `GET /history`, `DELETE /history` — история запросов.
- OpenAPI: `/docs`, `/openapi.json`.

## Быстрый старт

Требуется Python 3.12+.

```bash
python -m pip install -r requirements-dev.txt
uvicorn app:app --reload --port 8000
```

Проверка:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/taxonomy
```

Без запущенной Ollama сервис поднимется, но `/health` вернёт `degraded`,
а `/generate` и `/edit` — `503`. Для проверки пайплайна без модели включите демо-режим:

```bash
# Linux / macOS
APP_FAKE_LLM=1 uvicorn app:app --port 8000
```

```powershell
# Windows PowerShell
$env:APP_FAKE_LLM = "1"
uvicorn app:app --port 8000
```

### Реальная модель

Ожидается Ollama (или OpenAI-совместимый сервер) на `http://localhost:11434`.
Модель по умолчанию — `YandexGPT-5-Lite-8B` (выбор участника 4):

```bash
ollama pull hf.co/yandex/YandexGPT-5-Lite-8B-instruct-GGUF:Q4_K_M
python llm/check_model.py
```

Модуль генерации берётся из `llm/llm_module` без изменений.

## API

### `POST /generate`

```json
{
  "task": "Уведомить контрагента о задолженности по договору поставки",
  "draft": "Оплата просрочена на 20 дней",
  "form": "auto",
  "style": "auto",
  "sphere": "auto",
  "length": "auto",
  "fields": {
    "recipient": "Иванов Иван Иванович",
    "organization": "ООО «Ромашка»",
    "contract_number": "12 от 01.09.2026",
    "deadline": "5 рабочих дней"
  }
}
```

`fields` — значения плейсхолдеров из `prompts/data/taxonomy.json`.
Незаполненные поля остаются плейсхолдерами вида `[НОМЕР ДОГОВОРА]`,
модель не должна выдумывать данные.

Ответ содержит готовый текст, выбранный промпт, определённые параметры,
источники параметров (`explicit` / `auto` / `default` / `fallback` / `prompt_id`),
статистику генерации и список применённых чисток. Это позволяет интерфейсу
показывать, что именно выбрала система.

### `POST /edit`

```json
{
  "text": "Доводим до вашего сведения, что в целях проверки необходимы документы.",
  "style": "official",
  "length": "short"
}
```

### `GET /prompts`

`?form=memo&style=official&sphere=it&length=short&q=срок&limit=50&offset=0`

### Ошибки

| Код | Когда |
|---|---|
| 422 | неверные параметры запроса или комбинация полей |
| 404 | промпт не найден |
| 409 | промпт с таким id уже существует |
| 503 | Ollama/модель недоступны |
| 504 | таймаут генерации |
| 502 | прочая ошибка модели |

## Конфигурация

Переменные окружения (шаблон — `.env.example`):

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `APP_DB_PATH` | `backend/data/app.db` | путь к SQLite |
| `APP_LOG_CONTENT` | `0` | `1` — сохранять тексты запросов/ответов в истории |
| `APP_FAKE_LLM` | `0` | `1` — демо-ответ без Ollama |
| `APP_CORS_ORIGINS` | Streamlit/Gradio localhost | origin'ы через запятую |
| `LLM_BACKEND` | `ollama` | `ollama` или `openai` |
| `LLM_BASE_URL` | `http://localhost:11434` | адрес сервера модели |
| `LLM_MODEL` | `YandexGPT-5-Lite-8B...` | имя модели |
| `LLM_TIMEOUT` | `180` | таймаут запроса, сек |
| `LLM_RETRIES` | `1` | число повторов |

## База данных и конфиденциальность

При первом старте SQLite создаётся и заполняется промптами из
`prompts/data/prompts.json`. Новые промпты из файла добавляются при следующих
стартах, существующие записи не перезаписываются — правки через API сохраняются.

История хранит метаданные (endpoint, prompt_id, параметры, время, токены).
Текст запроса и ответа **не сохраняется**, пока явно не включён `APP_LOG_CONTENT=1`.
Для полной очистки истории: `DELETE /history`.

## Интеграция с модулями других участников

- **Участник 4 (LLM):** используется `llm.llm_module.generate_document`,
  `edit_text`, `LLMGenerator`; обработка ошибок/таймаутов уже подключена.
- **Участник 5 (выбор промпта):** сейчас `backend/selector.py` — эвристическая
  заглушка с тем же контрактом, что нужен backend. Заменить нужно только
  `select_prompt(...)`; она возвращает `Selection(entry, params, sources, relaxed)`.
  Явные параметры пользователя уже передаются в неё и имеют приоритет.
- **Участник 2 (промпты):** база читается из `prompts/data/prompts.json`,
  классификатор — из `prompts/data/taxonomy.json`, редактор — из `prompts/editor.json`.
- **Участник 1 (интерфейс):** OpenAPI и CORS готовы; `GET /taxonomy` отдаёт
  списки для селекторов, ответ `/generate` показывает выбранный промпт.
- **Участник 7 (DevOps/ИБ):** предусмотрены Docker, health-check, отключение
  хранения контента и локальный запуск без внешних запросов.

## Тесты

```bash
python -m pytest -q
```

`pytest.ini` добавляет в путь `llm/`, поэтому вместе с backend-тестами
запускаются и тесты модуля генерации. Тесты backend не требуют Ollama:
используется подменённый `LLMGenerator`/`FakeLLM` и временная SQLite.

## Docker

```bash
docker compose up --build
```

- backend: http://localhost:8000
- Ollama: http://localhost:11434

Первый запуск модели (скачивание ~5 ГБ, отдельный профиль):

```bash
docker compose --profile models run --rm ollama-pull
```

Проверка без модели:

```bash
# Linux/macOS
APP_FAKE_LLM=1 docker compose up --build backend
```

```powershell
# Windows PowerShell
$env:APP_FAKE_LLM = "1"
docker compose up --build backend
```

Данные лежат в томах `backend_data` и `ollama_models`.

## Ограничения

- SQLite рассчитан на один инстанс backend; для нескольких реплик нужен PostgreSQL.
- Автовыбор промпта — заглушка участника 5 (эвристики по ключевым словам),
  точность на датасете участника 3 ещё не измерена.
- Аутентификации нет: API предполагается доступным только локально/в доверенной сети.
