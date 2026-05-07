# ocr-service

Сервис извлечения текста из документов и изображений в формат Markdown. Ссылка на гитхаб - https://github.com/veranson-cyber/markitdown_service

## Назначение

- Конвертация PDF, DOCX, PPTX, XLSX, изображений и архивов в Markdown
- OCR изображений (включая сканы PDF) с поддержкой русского языка
- Используется `vector-sync-worker` для подготовки текста документов перед чанкингом и эмбеддингом

## Стек

- **FastAPI** + **uvicorn[standard]** — веб-фреймворк и ASGI-сервер
- **markitdown[all]** — Microsoft-овская библиотека-конвертер документов в Markdown
- **pdfminer.six** + **pdf2image** — обработка PDF
- **pytesseract** — Python-обёртка над Tesseract OCR
- **python-multipart** — приём файлов через multipart/form-data
- **pydantic** — валидация

### Системные зависимости (установлены в образе)

- **ffmpeg** — обработка мультимедиа и некоторых PDF
- **tesseract-ocr** + **tesseract-ocr-rus** — OCR с поддержкой русского
- **poppler-utils** — утилиты для работы с PDF

## Конфигурация (.env)

Сервис не требует переменных окружения помимо стандартных. В docker-compose задаётся:

| Переменная | Назначение | Значение |
|---|---|---|
| `PYTHONUNBUFFERED` | Отключение буферизации stdout (для логов) | `1` |

## Эндпоинты

| Метод | Путь | Описание |
|---|---|---|
| `GET` | `/convert/health` | Проверка состояния сервиса |
| `GET` | `/convert/supported-formats` | Список поддерживаемых форматов файлов |
| `POST` | `/convert/upload` | Конвертация документа. Принимает файл через multipart/form-data, возвращает Markdown. Поддерживает пулы воркеров для параллельной обработки |

## Запуск (вне Docker)

```bash
# Системные зависимости (Ubuntu/Debian):
apt-get install -y ffmpeg tesseract-ocr tesseract-ocr-rus poppler-utils

pip install -r requirements.txt
python markitdown_service.py --host 0.0.0.0 --port 8080
```
