import asyncio
import logging
from contextlib import asynccontextmanager
import uvicorn
from fastapi import FastAPI

from services.worker import VectorSyncWorker


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler()]  # вывод в stdout/stderr
)


# Объявляем переменную глобально, но пока НЕ инициализируем класс
worker: VectorSyncWorker = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global worker
    
    # 1. ИНИЦИАЛИЗАЦИЯ ПРОИСХОДИТ ЗДЕСЬ (внутри Event Loop)
    worker = VectorSyncWorker()
    
    # 2. Запускаем ресурсы воркера (открываем БД)
    await worker.start()
    
    # 3. Запускаем бесконечный цикл синхронизации БД в фоне
    db_task = asyncio.create_task(worker.db_sync_loop())
    
    yield
    
    # 4. Закрываем ресурсы при остановке
    db_task.cancel()
    if worker:
        await worker.stop()

app = FastAPI(title="Vector Sync Worker", lifespan=lifespan)

@app.post("/wake-up")
async def wake_up():
    """Сценарий А: Бэкенд сообщает, что в Postgres появились новые данные."""
    if worker:
        worker.db_sync_event.set()
    return {"status": "db_sync_triggered"}

@app.post("/scan-local")
async def scan_local():
    """Сценарий Б: Администратор вручную запускает сканирование папки uploads."""
    if worker:
        result = await worker.scan_local_directory()
        return result
    return {"status": "error", "detail": "Worker not initialized"}

if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8083)