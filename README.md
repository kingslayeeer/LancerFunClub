# Frontend

Поместите папку frontend в корень LancerFunClub. Запускайте команды из корня проекта.

## Backend (PowerShell)

```powershell
python -m pip install -r requirements.txt
$env:APP_FAKE_LLM = "1"
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Для реальной генерации запустите настроенную Ollama и уберите APP_FAKE_LLM перед запуском backend.

## Frontend (второй терминал)

```powershell
python -m pip install -r frontend/requirements.txt
python -m streamlit run frontend/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Откройте http://127.0.0.1:8501. Копирование доступно через значок в блоке результата.

Дополнительные требования объединяются с task. Произвольные правки выполняются повторной генерацией с черновиком и полем body, поскольку текущий /edit принимает только text, style и length. Сокращение и расширение используют /edit. Соблюдение свободных требований зависит от модели и шаблона.

Адрес API по умолчанию http://127.0.0.1:8000; настройка FRONTEND_API_URL предназначена только для доверенного локального backend. Не используйте внешние адреса для конфиденциальных документов.
