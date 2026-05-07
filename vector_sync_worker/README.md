# vector-sync-worker

Фоновый воркер индексации документов в векторную БД ChromaDB.

## Назначение

Связующее звено между `parser`/`backend` (источник документов) и `chroma` (векторная БД).

Поддерживает два сценария работы:

### Сценарий A — синхронизация из PostgreSQL (основной)

1. `parser` отправляет страницы в backend → backend сохраняет их в таблицы `parsed_pages` и `parsed_links` со статусом `pending`
2. backend дёргает webhook `POST /wake-up`
3. Воркер вытягивает все pending-записи из PostgreSQL
4. Скачивает документы по ссылкам (если есть `link_url`)
5. Конвертирует через `ocr-service` в Markdown
6. Разбивает тест на чанки, переводит в эмбеддинги через `embed-service`, загружает в ChromaDB
7. Помечает записи как обработанные

### Сценарий Б — сканирование локальной папки

1. По вызову `POST /scan-local` воркер сканирует папку `/app/uploads`(папка в докер контейнере(`/app/uploads`) монтируется с хостовой папкой uploads)
2. Обрабатывает найденные файлы через тот же пайплайн (OCR → чанкинг → эмбеддинг → Chroma)

## Стек

- **FastAPI** + **uvicorn** — HTTP-эндпоинты для webhook-триггеров
- **psycopg_pool 3.2.1** — пул соединений PostgreSQL
- **httpx 0.27.0** — асинхронные HTTP-клиенты к ocr-service и embed-service
- **chromadb 1.5.3** — клиент ChromaDB
- **pydantic-settings** — конфигурация
- **asyncio.Event** — координация фоновой обработки (избегаем параллельных запусков пайплайна)

### Ключевые компоненты

- `ChromaIngestPipeline` — основной пайплайн обработки документов
- `EmbedClient` — клиент embed-service
- `OCRClient` — клиент ocr-service

## Конфигурация (.env)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `POSTGRES_DSN` | DSN PostgreSQL | **обязательно** |
| `CHROMA_HOST` | Хост ChromaDB | `chroma` |
| `CHROMA_PORT` | Порт ChromaDB | `8001` |
| `OCR_SERVICE_URL` | URL ocr-service | `http://ocr-service:8080` |
| `EMBED_SERVICE_URL` | URL embed-service (базовый) | `http://embed-service:11434` |
| `EMBED_MODEL_NAME` | Имя модели эмбеддингов | `frida` |
| `BASE_SITE_URL` | Базовый URL корпоративного портала (для скачивания документов по относительным ссылкам)
| `UPLOAD_DIR` | Путь к папке с локальными документами (на хосте; монтируется в `/app/uploads`) | `./uploads` |
| `BATCH_SIZE` | Размер батча эмбеддингов при загрузке в Chroma | `64` |
| `CHUNK_SIZE` | Размер фрагмента документа в символах | `1000` |
| `CHUNK_OVERLAP` | Перекрытие между фрагментами | `200` |

## Эндпоинты

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/wake-up` | Триггер синхронизации из PostgreSQL. Вызывается из backend после загрузки новых документов парсером |
| `POST` | `/scan-local` | Ручное сканирование папки `/app/uploads` |

## Структура папки uploads

```
uploads/
├── <исходные файлы для индексации>
├── processed/    Обработанные файлы (создаётся автоматически)
└── error/        Файлы с ошибками обработки (создаётся автоматически)
```

## Запуск (вне Docker)

```bash
pip install -r requirements.txt
python app.py
```
