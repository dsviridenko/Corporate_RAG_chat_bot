from fastapi import Depends
from core.config import settings
from db.postgres import PostgresDB
from db.redis import RedisDB

from repositories.implementations import (
    PostgresMessageRepository,
    RedisMessageCache,
    PostgresFeedbackRepository,
)
from repositories.interfaces import IMessageRepository, IMessageCache, IFeedbackRepository
from services.chat_service import ChatService
from services.feedback_service import FeedbackService
from services.ingest_service import IngestService
from core.rag_client import rag_client, RagClient


# Базовые драйверы (синглтоны)
pg_db = PostgresDB(settings.postgres_dsn)
redis_db = RedisDB(settings.redis_url)


# Фабрики абстракций
def get_message_repository() -> IMessageRepository:
    return PostgresMessageRepository(pg_db)


def get_message_cache() -> IMessageCache:
    return RedisMessageCache(redis_db)


def get_feedback_repository() -> IFeedbackRepository:
    return PostgresFeedbackRepository(pg_db)


# Сборка сервисов
def get_session_service(
    repo: IMessageRepository = Depends(get_message_repository),
    cache: IMessageCache = Depends(get_message_cache),
) -> ChatService:
    return ChatService(repo=repo, cache=cache)


def get_feedback_service(
    repo: IFeedbackRepository = Depends(get_feedback_repository),
) -> FeedbackService:
    return FeedbackService(repo=repo)


def get_rag_client() -> RagClient:
    return rag_client


def get_ingest_service() -> IngestService:
    return IngestService(pg=pg_db)
