import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from core.dependencies import pg_db, redis_db
from core.rag_client import rag_client
from core.exceptions import SessionNotFoundError

from api.chat_routes import router as chat_router
from api.internal_routes import router as internal_router
from api.feedback_routes import router as feedback_router

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Управление жизненным циклом приложения.
    Заменяет устаревшие @app.on_event("startup") и @app.on_event("shutdown").
    """
    logger.info("Starting Backend API... Initializing resources.")
    
    # Открываем пулы и коннекты
    await pg_db.open()
    await redis_db.open()
    await rag_client.init()
    
    yield  # Приложение работает
    
    logger.info("Shutting down Backend API... Cleaning up resources.")
    
    # Закрываем ресурсы (чтобы не было утечек TCP-соединений)
    await pg_db.close()
    await rag_client.close()
    await redis_db.close()  # <-- Обязательно закрываем Redis!

# Инициализация FastAPI
app = FastAPI(
    title="Corporate RAG API Gateway",
    version="1.0.0",
    lifespan=lifespan
)

# Глобальный обработчик ошибок: если в любом сервисе вылетит SessionNotFoundError,
# FastAPI перехватит его здесь и отдаст красивый 404.
@app.exception_handler(SessionNotFoundError)
async def session_not_found_handler(request: Request, exc: SessionNotFoundError):
    logger.warning("Session not found requested: %s", request.url.path)
    return JSONResponse(
        status_code=404, 
        content={"detail": "Session not found or expired. Please start a new chat."}
    )

# Подключение роутов
app.include_router(chat_router, prefix="/api")
app.include_router(internal_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")
