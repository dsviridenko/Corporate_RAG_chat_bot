# RAG-чат-бот по корпоративной базе знаний

Микросервисная RAG-система (Retrieval-Augmented Generation) для интеллектуального поиска и ответов на вопросы по внутренним документам. Полностью докеризована, рассчитана на развёртывание в **изолированном контуре** (без доступа в интернет на целевом хосте).

Используются:
- **FRIDA** — модель эмбеддингов (запускается через Ollama, запекается в образ)
- **DiTy/cross-encoder-russian-msmarco** — переранжирование результатов
- **ChromaDB** — векторная база знаний
- **PostgreSQL + Redis** — история чатов и кэш сессий

---

## Архитектура

```
                                ┌──────────────┐
              Пользователь ───► │   Frontend   │  (nginx, /api/* → backend)
                                │ (порт 7860)  │
                                └──────┬───────┘
                                       │
                                ┌──────▼───────┐
                                │   Backend    │  Сессии, история, ingest
                                │  (FastAPI)   │
                                └──────┬───────┘
                                       │
                                ┌──────▼───────┐       ┌──────────┐
                                │ RAG-Service  ├──────►│ Rerank   │
                                │              ├──┐    └──────────┘
                                └──────┬───────┘  │    ┌──────────┐
                                       │          └───►│  Embed   │
                                       ▼               └──────────┘
                                ┌──────────────┐
                                │   ChromaDB   │
                                │ (векторы)    │
                                └──────▲───────┘
                                       │
                                ┌──────┴───────┐       ┌──────────┐
                                │ Vector-Sync- ├──────►│   OCR    │
                                │   Worker     │       └──────────┘
                                └──────▲───────┘
                                       │
                                ┌──────┴───────┐
                                │  PostgreSQL  │◄──── Parser (хост А)
                                │ (документы,  │      отправляет страницы
                                │  история)    │      через nginx-прокси
                                └──────────────┘
```

### Сервисы

| Сервис | Назначение | Порт (внутренний) |
|---|---|---|
| `frontend` | Веб-интерфейс чата (статика nginx + прокси `/api/*` в backend) | 80 → 7860 наружу |
| `backend` | API-шлюз: сессии, история чатов, ingest документов | 8000 |
| `rag-service` | Поиск в Chroma + переранжирование + генерация ответа через LLM | 7002 |
| `embed-service` | Сервис эмбеддингов (Ollama + модель FRIDA, запечена в образ) | 11434 |
| `rerank-service` | Cross-encoder для переранжирования результатов | 8003 |
| `chroma` | Векторная база данных | 8001 |
| `postgres` | История чатов, документы, источники ответов | 5432 |
| `redis` | Кэш сессий пользователей | 6379 |
| `ocr-service` | Извлечение текста из PDF/изображений (tesseract + poppler) | 8080 |
| `vector-sync-worker` | Фоновая индексация документов из PostgreSQL в Chroma | 8083 |
| `parser` (отдельно) | Парсинг HTML/PHP-файлов корпоративного портала и загрузка в backend | — |

---

## Требования

- **Docker** v20.10+
- **Docker Compose** v2.0+
- **Disk**: ~20 ГБ свободного места под образы и данные

---

## Быстрый старт (для разработки)

Подходит, когда машина имеет доступ в интернет и используется для разработки.

```bash
# 1. Заполнить переменные окружения
cp .env.example .env
# Открыть .env и заполнить как минимум: LLM_URL, LLM_MODEL_NAME,
# POSTGRES_DSN, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB

# 2. Собрать и запустить
docker compose -f docker-compose.dev.yaml up -d --build

# 3. Открыть интерфейс
# http://localhost:7860
```

> Модели FRIDA и cross-encoder скачиваются автоматически при сборке `embed-service` и `rerank-service` — нужен интернет на машине сборки.

---

## Развёртывание в изолированном контуре (двухэтапное)

Для prod-сценария: сборка на машине с интернетом → перенос образов → запуск на закрытом хосте.

### Этап 1. Сборка образов (хост с интернетом)

```bash
git clone <repo>
cd <repo>
cp .env.example .env
# Заполнить .env (как минимум обязательные поля)

# Сборка всех образов с тегами rag-bot/<service>:latest
docker compose -f docker-compose.dev.yaml build

# Экспорт в tar-архив (включая внешние образы Chroma/Redis/Postgres)
docker save -o rag-bot-images.tar \
  rag-bot/embed-service:latest \
  rag-bot/rerank-service:latest \
  rag-bot/rag-service:latest \
  rag-bot/backend:latest \
  rag-bot/frontend:latest \
  rag-bot/ocr-service:latest \
  rag-bot/vector-sync-worker:latest \
  chromadb/chroma:latest \
  redis:7-alpine \
  postgres:15-alpine
```

### Этап 2. Перенос на целевой хост

Перенесите на изолированный хост:

1. `rag-bot-images.tar` (архив с образами)
2. `docker-compose.prod.yaml` (конфигурация запуска без `build:`)
3. `.env` (с заполненными значениями для prod — **обязательно сменить `INGEST_API_KEY`** - ключ, который нужен, чтобы парсер переслал информацию на бэкенд)
4. Папку для документов (путь указывается в `UPLOAD_DIR` в `.env`) — DevOps создаёт её самостоятельно
5. Вставить окно с чатом в код портала через iframe(сам код портала не выложен из соображений безопасности)
```text
<div class="main-content__full__edit-page" style="flex-direction: column; padding: 0 !important; background: transparent !important; border: none !important; box-shadow: none !important;">
			<!-- .....Редактируемый контент.... --> <br>
			
			<!-- Контейнер для айфрейма -->
			<div style="width: 100%; display: flex; flex-direction: column; flex-grow: 1; padding: 0; margin: 0;">
				<iframe 
					src="http://<адрес_сервера>:7860/" 
					width="100%" 
					style="
						border: 1px solid #e2e8f0;             /* Аккуратная светло-серая рамка */
						border-radius: 16px;                   /* Скругления углов */
						background: #ffffff;                   /* Чистый белый фон */
						box-shadow: 0 10px 40px -10px rgba(22, 33, 54, 0.05); /* Мягкая премиальная тень */
						display: block;
						height: calc(100vh - 200px);
					"
					allow="clipboard-write"
					title="Чат-бот">
				</iframe>
			</div> 
		</div>
```

### Этап 3. Запуск (изолированный хост)

```bash
# Загрузить образы в Docker
docker load -i rag-bot-images.tar

# Запустить стек
docker compose -f docker-compose.prod.yaml up -d

# Проверить статус
docker compose -f docker-compose.prod.yaml ps
```

После запуска интерфейс доступен на `http://<host>:7860`.

Дополнительно открыты:
- `5432` (PostgreSQL) — для подключения DB-клиентов (DBeaver, psql) к базе чатов
- `8083` (vector-sync-worker) — для ручного вызова `POST /scan-local` (индексация локальной папки uploads)

Остальные сервисы доступны только внутри Docker-сети.

Интерфейс состоит из окна чата и предназначен для встраивания через iframe на страницу портала.

---

## Загрузка документов через парсер

Парсер (`parser/`) — отдельное приложение, которое:
1. Сканирует папку с HTML/PHP-файлами портала
2. Извлекает текст и ссылки на документы
3. Отправляет батчи страниц в backend через nginx-прокси

Парсер обычно запускается на **отдельном хосте А**, имеющем сетевой доступ к хосту с основным стеком (хост Б).

```bash
cd parser
cp .env.example .env
# Прописать в .env:
#   BACKEND_URL=http://<host_Б>:7860/api/internal/ingest/batch
#   INGEST_TOKEN=<то же значение, что INGEST_API_KEY основного стека>

# Положить файлы для парсинга в ./data/
# При необходимости отредактировать ./config.yaml (исключённые папки)

# Запуск (одноразовый — контейнер завершится после обработки)
docker compose up --build
```

После загрузки страниц в базу postgres `vector-sync-worker` автоматически начнет выгружать их из БД, обработает и загрузит в векторную БД Chroma.

---

## Использование

### Веб-интерфейс
Встроен в UI портала через Iframe

### Очистить сессию
Кнопка «Очистить сессию» в интерфейсе — сбрасывает историю текущего диалога.

### Прямой доступ к API (для разработки)
В dev-сборке (`docker-compose.dev.yaml`) backend и другие сервисы доступны напрямую:
- `http://localhost:8000/docs` — Swagger UI backend
- `http://localhost:7002/docs` — Swagger rag-service
- `http://localhost:8001` — ChromaDB heartbeat

В prod все эти порты закрыты — доступ только через nginx на 7860.

---

## Конфигурация

Все настройки описаны в [`.env.example`](.env.example) с комментариями к каждой переменной (формат, дефолтные значения, обязательность).

**Обязательные переменные:**
- `LLM_URL` — endpoint LLM
- `LLM_MODEL_NAME` — имя модели
- `POSTGRES_DSN`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` — подключение к PostgreSQL
- `INGEST_API_KEY` — ключ для авторизации запросов парсера (**обязательно сменить для prod**)
- `BASE_SITE_URL` — базовый URL портала, документы которого индексирует `vector-sync-worker`
- `UPLOAD_DIR` — путь к папке с документами на хосте (для prod)

---

## Структура проекта

```text
.
├── backend/                  API-шлюз (FastAPI: сессии, история, ingest)
├── embed-service/            Сервис эмбеддингов (Ollama + FRIDA)
├── rerank-service/           Cross-encoder для переранжирования
├── rag-service/              Поиск + генерация ответа
├── ocr-service/              OCR PDF/изображений (markitdown + tesseract)
├── vector_sync_worker/       Фоновый индексатор документов в Chroma
├── frontend/                 Веб-UI на nginx (статика + прокси /api/*)
├── parser/                   Отдельный парсер HTML/PHP-страниц портала
├── uploads/                  Папка с документами (создаётся DevOps; путь в UPLOAD_DIR)
├── docker-compose.dev.yaml   Сборка образов на машине с интернетом
├── docker-compose.prod.yaml  Запуск в изолированном контуре (только image:)
├── .env.example              Шаблон конфигурации с комментариями
└── README.md
```

---

## Диагностика

| Проблема | Что проверить |
|---|---|
| `connection refused` на порту 8000/8001/etc. при prod-запуске | Это нормально — в prod все порты, кроме 7860, закрыты |
| Парсер получает 413 Request Entity Too Large | Уменьшить `BATCH_SIZE` в `parser/.env` или увеличить `client_max_body_size` в `frontend/nginx.conf` |
| Бот не находит документы | Проверить, что `vector-sync-worker` отработал: `docker logs <vector-sync-worker>` |
| `embed-service` не запускается | Сборка не завершилась — проверьте, что во время `docker compose build` был интернет |
| `INGEST_API_KEY` mismatch при отправке парсера | Значение в `parser/.env` (как `INGEST_TOKEN`) должно совпадать с `INGEST_API_KEY` в основном `.env` |