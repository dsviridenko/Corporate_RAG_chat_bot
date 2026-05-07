# Фоновый воркер: сканирует PostgreSQL на наличие новых документов,
# отправляет их в ocr-service для распознавания текста,
# затем создаёт эмбеддинги и индексирует их в Chroma.
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "app.py"]
