# frontend

Веб-интерфейс чат-бота. Статика, обслуживаемая через nginx с прокси на backend.

## Назначение

- Чат-интерфейс для конечного пользователя
- Reverse-proxy для всех запросов к backend через путь `/api/*`
- Точка входа в систему — единственный сервис, доступный извне в prod-конфигурации

## Стек

- **HTML5 + Vanilla JavaScript + CSS** — без фреймворка, без сборщика
- **nginx:alpine** — веб-сервер для статики и проксирования
- Шрифт **Rubik** с Google Fonts (загружается с CDN)

## Структура

```
frontend/
├── index.html          Разметка интерфейса
├── css/styles.css      Стили
├── js/
│   ├── config.js       API_BASE = '/api', заголовки сессии
│   ├── api.js          HTTP-обёртки (fetch к backend)
│   └── chat.js         Логика чата, рендеринг сообщений и источников
├── img/                Иконки и графика
├── nginx.conf          Конфигурация nginx (статика + прокси /api/*)
└── Dockerfile
```

## Конфигурация nginx

- `location /` — отдаёт статику из `/usr/share/nginx/html`, разрешает встраивание в iframe (CSP `frame-ancestors *`)
- `location /api/` — проксирует на `http://backend:8000` с таймаутами 180s и лимитом тела 50MB (для батчей парсера)

## Endpoints (вызываются с фронтенда к backend через nginx)

| Метод | Путь | Когда используется |
|---|---|---|
| `POST` | `/api/chat/ask` | Отправка вопроса. Тело: `{question, session_id?, client_msg_id?, n_results?}` |
| `DELETE` | `/api/chat/session/{session_id}` | Кнопка «Очистить сессию» |
| `POST` | `/api/feedback` | Отправка оценки/комментария к ответу |


## Конфигурация (.env)

Сервис не требует переменных окружения — все URL зашиты в `nginx.conf` (использует Docker-DNS-имя `backend`). Если нужно поменять адрес backend — правится `nginx.conf`.

## Доступ

После запуска:
- Внутри Docker-сети: `http://frontend:80`
- Снаружи (dev и prod): `http://<host>:7860`

В prod это **единственный** порт, открытый наружу — все остальные сервисы доступны только внутри Docker-сети.
