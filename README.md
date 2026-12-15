# LancerFunClub — ИИ-помощник по деловым документам

MVP генератора и редактора деловых документов на локальной LLM.
Пользователь описывает задачу и при необходимости вставляет черновик — система
определяет параметры документа, выбирает подходящий промпт, генерирует текст и
выполняет постобработку. Всё работает локально: конфиденциальные письма не
уходят во внешние сервисы.

**Стек:** Python · FastAPI · SQLite · Ollama (YandexGPT-5-Lite-8B) · Docker.

---

## Как это работает

```
запрос пользователя (задача + черновик)
        │
        ▼
определение параметров: форма × стиль × сфера × объём
        │
        ▼
выбор промпта: модуль участника 5 (классификация + поиск + ранжирование),
резерв — эвристика backend
        │
        ▼
подстановка полей в шаблон промпта
        │
        ▼
локальная LLM (Ollama / OpenAI-совместимый сервер)
        │
        ▼
постобработка: убрать markdown, вступления, лишние пустые строки
        │
        ▼
готовый документ + выбранный промпт + параметры + статистика
```

Пайплайн реализован в backend. Модуль генерации — `llm/llm_module`
(участник 4), база промптов и классификатор — `prompts/` (участник 2),
выбор промпта — `selector/` (участник 5). Если классификатор недоступен,
backend переключается на резервную эвристику и продолжает работу.

---

## Структура репозитория

```
LancerFunClub/
├── app.py                  # точка входа: uvicorn app:app
├── backend/                # backend: API, БД, пайплайн, тесты (участник 6)
│   ├── main.py             # create_app()
│   ├── routers/            # /generate, /edit, /history, /prompts
│   ├── selector.py         # интеграция с модулем выбора промпта
│   ├── heuristic_selector.py # резервный эвристический подбор
│   ├── text_processing.py  # постобработка ответа модели
│   ├── fake_llm.py         # демо-режим без Ollama
│   └── README.md           # подробная документация backend
├── selector/               # выбор промпта (участник 5)
│   ├── service.py          # select_prompt: классификация → поиск → ранжирование
│   ├── classifier.py       # извлечение параметров через LLM
│   ├── search.py           # поиск кандидатов по форме
│   ├── ranking.py          # ранжирование и резервный промпт
│   └── fallback.py
├── llm/                    # модуль локальной LLM (участник 4)
│   ├── llm_module/         # LLMGenerator, generate_document, edit_text
│   └── README.md
├── prompts/                # база промптов и классификатор (участник 2)
│   ├── data/
│   │   ├── taxonomy.json   # формы, стили, сферы, объёмы
│   │   ├── prompts.json    # 15 промптов MVP
│   │   └── stop_words.json
│   ├── editor.json         # промпт-редактор
│   └── README.md
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
└── .env.example
```

---

## Быстрый старт

Требуется Python 3.12+.

```bash
python -m pip install -r requirements-dev.txt
uvicorn app:app --reload --port 8000
```

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- OpenAPI: http://localhost:8000/openapi.json
- Health-check: http://localhost:8000/health

### Демо без Ollama

Чтобы проверить сквозной сценарий без запуска модели, включите детерминированную
заглушку LLM:

```bash
# Linux / macOS
APP_FAKE_LLM=1 uvicorn app:app --port 8000

# Windows PowerShell
$env:APP_FAKE_LLM = "1"
uvicorn app:app --port 8000
```

### Реальная модель

Нужен запущенный Ollama (или OpenAI-совместимый сервер) на `http://localhost:11434`.

```bash
ollama pull hf.co/yandex/YandexGPT-5-Lite-8B-instruct-GGUF:Q4_K_M
python llm/check_model.py
uvicorn app:app --port 8000
```

Подробнее о моделях, квантизации и бенчмарке — в [`llm/README.md`](llm/README.md).

---

## API

| Метод | Путь | Назначение |
|---|---|---|
| `POST` | `/generate` | Сгенерировать документ по описанию задачи |
| `POST` | `/edit` | Отредактировать готовый текст |
| `GET` | `/prompts` | Список промптов с фильтрацией и поиском |
| `GET` | `/prompts/{id}` | Получить промпт |
| `POST` | `/prompts` | Добавить промпт |
| `PUT` | `/prompts/{id}` | Обновить промпт |
| `DELETE` | `/prompts/{id}` | Удалить промпт |
| `GET` | `/taxonomy` | Классификатор параметров для интерфейса |
| `GET` | `/health` | Состояние backend и доступность модели |
| `GET` | `/history` | История запросов (метаданные) |
| `DELETE` | `/history` | Очистить историю |

### Пример `POST /generate`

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

Ответ содержит готовый текст, выбранный `prompt_id`, определённые параметры и
источники их выбора (`explicit` / `auto` / `default` / `fallback` / `prompt_id`),
статистику генерации и список применённых чисток. Поле `selection` показывает,
как выбран промпт: `exact`, `ranked`, `fallback`, `heuristic` или `prompt_id`.

Незаполненные поля остаются плейсхолдерами вида `[НОМЕР ДОГОВОРА]` — модель не
должна выдумывать данные.

---

## Конфигурация

Переменные окружения (шаблон — [`.env.example`](.env.example)):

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

---

## Приватность

- Всё выполняется локально, без внешних API.
- История хранит только метаданные: endpoint, `prompt_id`, параметры, время,
  токены. Текст запроса и ответа **не сохраняется**, пока явно не включён
  `APP_LOG_CONTENT=1`.
- Очистка истории: `DELETE /history`.
- База SQLite создаётся локально и не входит в git.

---

## Тесты

```bash
python -m pytest -q
```

`pytest.ini` добавляет `llm/` в путь, поэтому запускаются и backend-тесты, и
тесты модуля генерации. Ollama для тестов не нужна: используется подменённый
`LLMGenerator`/`FakeLLM` и временная SQLite.

Проверка уже запущенного сервиса:

```bash
python backend/smoke_test.py http://127.0.0.1:8000
```

Скрипт проверяет health, справочник, базу промптов, генерацию, авто-выбор,
редактирование, приватность истории, CRUD и OpenAPI.

---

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
APP_FAKE_LLM=1 docker compose up --build backend
```

Данные сохраняются в томах `backend_data` и `ollama_models`. У backend есть
`HEALTHCHECK`, у Ollama — свой health-check; backend стартует после готовности
Ollama.

---

## Документация по модулям

| Модуль | Документация |
|---|---|
| Backend: API, БД, пайплайн, интеграция | [`backend/README.md`](backend/README.md) |
| Выбор промпта (модуль участника 5) | `selector/` |
| Локальная LLM: запуск, квантизация, бенчмарк | [`llm/README.md`](llm/README.md) |
| База промптов и классификатор | [`prompts/README.md`](prompts/README.md) |

---

## Ограничения MVP

- SQLite рассчитан на один инстанс backend; для нескольких реплик нужен PostgreSQL.
- Автовыбор промпта выполняет модуль участника 5; точность на датасете QA ещё
  не измерена. Если классификатор недоступен, backend использует резервную эвристику.
- Аутентификации нет: API предполагается доступным только локально или в доверенной сети.
