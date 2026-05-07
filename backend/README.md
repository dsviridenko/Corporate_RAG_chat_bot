# backend

API-шлюз RAG-системы. Принимает запросы от фронтенда и парсера, оркестрирует обращения к `rag-service`, хранит сессии в Redis и историю чатов в PostgreSQL.

## Назначение

- Управление сессиями пользователей (создание, инвалидация, TTL)
- Передача вопросов в `rag-service` и возврат ответа с источниками
- Сохранение истории диалога (Redis для активных сессий + PostgreSQL для постоянного хранения)
- Приём документов от парсера (`/api/internal/ingest/*`) с авторизацией по API-ключу
- Уведомление `vector-sync-worker` о появлении новых документов
- Сбор пользовательской обратной связи (feedback)

## Стек

- **FastAPI** + **uvicorn** — веб-фреймворк и ASGI-сервер
- **httpx** — асинхронный HTTP-клиент для вызова `rag-service` и webhook'а воркера
- **psycopg[binary,pool]** — асинхронный PostgreSQL-драйвер с пулом соединений (10–50)
- **redis** — кэш активных сессий
- **pydantic / pydantic-settings** — валидация и конфигурация

## Структура

```
backend/
├── app.py                  Точка входа FastAPI
├── api/                    Роутеры HTTP-эндпоинтов
├── services/               Бизнес-логика (chat, feedback, ingest, sources)
├── repositories/           Абстракции и реализации хранилищ (PG, Redis)
├── db/                     Низкоуровневые клиенты PostgreSQL и Redis
├── schemas/                Pydantic-модели запросов/ответов
└── core/config.py          Настройки через переменные окружения
```

## Конфигурация (.env)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `POSTGRES_DSN` | DSN PostgreSQL (формат `postgresql+asyncpg://user:pass@host:port/db`) | **обязательно** |
| `REDIS_URL` | Строка подключения к Redis | `redis://memory_redis:6379/0` |
| `RAG_URL` | URL `rag-service` (внутри Docker-сети) | `http://rag-service:7002` |
| `REQUEST_TIMEOUT` | Таймаут HTTP-запросов backend → rag-service (секунды) | `180` |
| `MAX_HISTORY_MESSAGES` | Сколько последних сообщений диалога передаётся в LLM | `10` |
| `INGEST_API_KEY` | API-ключ для эндпоинтов `/api/internal/ingest/*` (синхронизирован с парсером) | `dev-key` |
| `WORKER_WEBHOOK_URL` | URL для пробуждения `vector-sync-worker` после ingest'а | `http://vector-sync-worker:8083/wake-up` |

## Эндпоинты

Все маршруты подключены с префиксом `/api`.

### Чат (`/api/chat`)

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/api/chat/ask` | Задать вопрос боту. Принимает `{question, session_id?, client_msg_id?, n_results?}`. Создаёт сессию при отсутствии, обращается к `rag-service`, сохраняет историю, возвращает `{answer, sources, session_id}` |
| `DELETE` | `/api/chat/session/{session_id}` | Закрыть сессию (помечается неактивной в БД, вычищается из Redis) |

### Обратная связь (`/api/feedback`)

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/api/feedback` | Сохранить оценку и комментарий пользователя к ответу |

### Внутренние (`/api/internal`) — требуют заголовок `X-API-Key`

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/api/internal/ingest` | Загрузить одну страницу (для тестов и точечных загрузок) |
| `POST` | `/api/internal/ingest/batch` | Загрузить батч страниц от парсера. Принимает `{"pages": [{source_url, title, content, links}]}` |

## Схема базы данных

Создаётся автоматически при старте backend ([backend/db/postgres.py:35-149](backend/db/postgres.py#L35-L149) — метод `ensure_schema`).

### Связи между таблицами

```
sessions ─┬─< messages ─┬─< feedback (по user_message_id, bot_message_id)
          └─< feedback ─┘

parsed_pages ─< parsed_links
```

### Таблица `sessions` — пользовательские сессии

| Колонка | Тип | Описание |
|---|---|---|
| `session_id` | `TEXT PRIMARY KEY` | Уникальный идентификатор сессии (UUID, генерируется backend'ом) |
| `user_id` | `VARCHAR` | Идентификатор пользователя |
| `status` | `TEXT NOT NULL` | Статус сессии: `active` или `inactive` |
| `created_at` | `TIMESTAMPTZ NOT NULL` | Момент создания сессии |
| `updated_at` | `TIMESTAMPTZ NOT NULL` | Последнее изменение статуса/полей |
| `completed_at` | `TIMESTAMPTZ NULL` | Момент закрытия сессии (для `inactive`) |
| `metadata` | `JSONB NULL` | Произвольные метаданные сессии (для будущих расширений) |

### Таблица `messages` — сообщения диалога

| Колонка | Тип | Описание |
|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | Внутренний автоинкремент |
| `session_id` | `TEXT NOT NULL` | FK на `sessions.session_id` (`ON DELETE CASCADE`) |
| `client_msg_id` | `TEXT UNIQUE` | Уникальный код сообщения от фронтенда — защита от дублей при ретраях |
| `role` | `TEXT NOT NULL` | Роль автора: `user`, `assistant`, `system` |
| `content` | `TEXT NOT NULL` | Текст сообщения |
| `sources` | `JSONB NULL` | Массив источников ответа (только для `assistant`): `[{type, source, link_url, processed_at}, ...]` |
| `turn_index` | `INTEGER` | Порядковый номер сообщения в сессии (от 0) |
| `created_at` | `TIMESTAMPTZ NOT NULL` | Время сохранения |

### Таблица `feedback` — обратная связь по ответам

| Колонка | Тип | Описание |
|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | Внутренний автоинкремент |
| `session_id` | `TEXT NOT NULL` | FK на `sessions.session_id` (`ON DELETE CASCADE`) |
| `user_message_id` | `BIGINT` | FK на `messages.id` — вопрос пользователя (`ON DELETE SET NULL`) |
| `bot_message_id` | `BIGINT` | FK на `messages.id` — ответ бота (`ON DELETE SET NULL`) |
| `question` | `TEXT` | Снапшот текста вопроса (на случай удаления `messages`) |
| `answer` | `TEXT` | Снапшот текста ответа |
| `rating` | `VARCHAR(20) NOT NULL` | Оценка: `helpful`, `not helpful` |
| `comment` | `TEXT` | Свободный комментарий пользователя |
| `created_at` | `TIMESTAMPTZ NOT NULL` | Время отправки оценки |

### Таблица `parsed_pages` — страницы от парсера

Сюда сохраняются результаты `POST /api/internal/ingest/batch`. `vector-sync-worker` забирает строки со статусом `pending` и индексирует их в Chroma.

| Колонка | Тип | Описание |
|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | Внутренний автоинкремент |
| `source_url` | `TEXT UNIQUE NOT NULL` | URL страницы на портале (уникален — повторная загрузка обновляет запись) |
| `title` | `TEXT` | Заголовок страницы (`h1`/`h2`/`h3`) |
| `content` | `TEXT NOT NULL` | Очищенный текст страницы |
| `content_hash` | `TEXT NOT NULL` | SHA-256 от `content` — для отслеживания изменений |
| `sync_status` | `VARCHAR(20) NOT NULL DEFAULT 'pending'` | Статус индексации: `pending`, `processing`, `success`, `error` |
| `created_at` | `TIMESTAMPTZ NOT NULL` | Время первой загрузки |
| `updated_at` | `TIMESTAMPTZ NOT NULL` | Время последнего обновления (при upsert'е) |

### Таблица `parsed_links` — ссылки на документы со страниц

| Колонка | Тип | Описание |
|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | Внутренний автоинкремент |
| `page_id` | `BIGINT` | FK на `parsed_pages.id` (`ON DELETE CASCADE`) |
| `link_text` | `TEXT NOT NULL` | Видимый текст ссылки (имя документа) |
| `link_url` | `TEXT NOT NULL` | URL документа (PDF/DOCX/...) |
| `sync_status` | `VARCHAR(20) NOT NULL DEFAULT 'pending'` | Статус индексации документа |
| `created_at` | `TIMESTAMPTZ NOT NULL` | Время добавления |
| `updated_at` | `TIMESTAMPTZ NOT NULL` | Время последнего обновления |

> При повторной отправке страницы парсером все её `parsed_links` удаляются и пересоздаются заново — это гарантирует консистентность списка ссылок с актуальной версией страницы.

## Запуск (вне Docker)

```bash
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```
