# parser

Парсер HTML/PHP-страниц корпоративного портала. Запускается отдельно от основного стека (как правило — на хосте, где лежат исходники сайта).

## Назначение

1. Сканирует папку `./data/` с исходниками сайта. Папку `./data/` Нужно создать в директории, как указано в структуре ниже.
2. Находит файлы `index_inc.php` и `index_right.php`
3. Очищает PHP-теги, парсит HTML через BeautifulSoup
4. Извлекает заголовок (`h1/h2/h3`), текст и ссылки на документы (PDF, DOCX, XLSX и т.д.)
5. Группирует страницы по URL (склеивает `index_inc` и `index_right` одной страницы)
6. Отправляет батчи в backend через POST на `/api/internal/ingest/batch`

После загрузки backend уведомляет `vector-sync-worker`, который индексирует данные в Chroma.

## Стек

- **Python 3.11**
- **requests 2.31.0** — HTTP-клиент
- **beautifulsoup4 4.12.3** — парсинг HTML
- **PyYAML 6.0.1** — чтение `config.yaml`
- **python-dotenv** — загрузка `.env`

> Это **консольный скрипт** (не HTTP-сервер). Контейнер выполняет работу и завершается.

## Структура

```
parser/
├── parser.py              Точка входа
├── config.yaml            Список исключённых папок (admin, bitrix, vendor)
├── data/                  Исходники сайта (монтируются ro в /app/data)
├── .env                   Конфигурация (создаётся из .env.example)
├── docker-compose.yaml    Запуск парсера
└── Dockerfile
```

## Конфигурация (.env)

| Переменная | Назначение | Пример |
|---|---|---|
| `BACKEND_URL` | Полный URL ingest-эндпоинта | `http://<host_основного_стека>:7860/api/internal/ingest/batch` |
| `INGEST_TOKEN` | API-ключ авторизации (значение `INGEST_API_KEY` основного стека) | **обязательно** |
| `BATCH_SIZE` | Размер пачки страниц в одном POST | `10` |

### Два сценария значений `BACKEND_URL`

**Парсер на отдельном хосте (типовой prod-сценарий):**
```
BACKEND_URL=http://<host_основного_стека>:7860/api/internal/ingest/batch
```
Запрос идёт через nginx-прокси фронтенда — backend не нужно публиковать наружу.

**Парсер на том же хосте, что и основной стек:**
```
BACKEND_URL=http://backend:8000/api/internal/ingest/batch
```
Требует подключения парсера к сети `rag_network` (раскомментировать секцию `networks` в `docker-compose.yaml`).

## Endpoints

Парсер не предоставляет HTTP-сервера. Он **вызывает** один эндпоинт backend:

| Метод | Путь | Заголовки | Тело |
|---|---|---|---|
| `POST` | `BACKEND_URL` (`/api/internal/ingest/batch`) | `X-API-Key: <INGEST_TOKEN>` | `{"pages": [{"source_url", "title", "content", "links": [{"doc_name", "url"}]}]}` |

## Запуск

```bash
cp .env.example .env
# Заполнить BACKEND_URL и INGEST_TOKEN

# Положить исходники сайта в ./data/
# (Опционально) отредактировать ./config.yaml

docker compose up --build
# Контейнер отработает и завершится
```

Логи покажут количество обработанных файлов, отправленных батчей и ошибок.
