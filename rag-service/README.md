# rag-service

Ядро RAG-пайплайна: преобразует вопрос пользователя в ответ на основе документов из базы знаний.

## Назначение

Получает вопрос от backend и выполняет полный RAG-цикл:

1. **Query rewriting** — переписывает вопрос с учётом истории диалога (убирает местоимения, уточняет неоднозначные ссылки)
2. **Embedding** — векторизует переформулированный вопрос через `embed-service`
3. **Vector search** — ищет релевантные чанки в ChromaDB
4. **Reranking** — переранжирует кандидатов через `rerank-service` (cross-encoder)
5. **Generation** — генерирует финальный ответ через LLM на основе выбранных чанков

## Стек

- **FastAPI** + **uvicorn** — веб-фреймворк и ASGI-сервер
- **httpx** — асинхронные HTTP-клиенты к LLM, embed-service и rerank-service
- **chromadb** — клиент векторной БД (sync-клиент обёрнут в `ThreadPoolExecutor` для асинхронности)
- **pydantic / pydantic-settings** — валидация и конфигурация
- **numpy<2.0.0** — зависимость chromadb

## Структура (компоненты, инициализируемые в lifespan)

- `LLMClient` — обращения к LLM (rewriting и generation)
- `EmbedClient` — клиент embed-service
- `RerankClient` — клиент rerank-service
- `ChromaDBClient` — обёртка над chromadb
- `Retriever` — векторный поиск с overfetch
- `Reranker` — переранжирование кандидатов
- `Generator` — формирование промта и вызов LLM
- `QueryRewriter` — переформулирование запроса по истории

## Конфигурация (.env)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `CHROMA_HOST` | Хост ChromaDB | `chroma` |
| `CHROMA_PORT` | Порт ChromaDB | `8001` |
| `EMBED_URL` | URL endpoint'а эмбеддингов | `http://embed-service:11434/api/embeddings` |
| `EMBED_MODEL_NAME` | Имя модели эмбеддингов в Ollama | `frida` |
| `LLM_URL` | URL LLM-провайдера (OpenAI-совместимый) | **обязательно** |
| `LLM_MODEL_NAME` | Имя модели LLM | **обязательно** |
| `API_KEY` | API-ключ LLM-провайдера (для OpenRouter и др.) | пусто |
| `RERANK_URL` | URL endpoint'а переранжирования | `http://rerank-service:8003/api/rerank` |
| `REQUEST_TIMEOUT` | Таймаут запросов к LLM (секунды) | `60` |

> В docker-compose значение из `RAG_TIMEOUT` пробрасывается в контейнер как `REQUEST_TIMEOUT` (поле `request_timeout` в `config.py`).

## Эндпоинты

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/rag` | Основной RAG-пайплайн. Запрос: `{query, n_results?, history?}`. Ответ: `{answer, retrieved, rewritten_query}`. `retrieved` содержит чанки с метаданными (source, link_url, type, processed_at) |
| `GET` | `/health` | Проверка состояния сервиса. Возвращает статус и количество документов в коллекции Chroma |

## Запуск (вне Docker)

```bash
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 7002
```
