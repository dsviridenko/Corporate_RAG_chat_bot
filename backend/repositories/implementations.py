from typing import List, Dict, Optional
from repositories.interfaces import IMessageRepository, IMessageCache, IFeedbackRepository
from db.postgres import PostgresDB
from db.redis import RedisDB

class PostgresMessageRepository(IMessageRepository):
    """Конкретная реализация для PostgreSQL"""

    def __init__(self, pg_db: PostgresDB):
        self.pg = pg_db

    async def create_session(self, session_id: str) -> None:
        await self.pg.create_session(session_id)

    async def load_last_messages(self, session_id: str, limit: int) -> List[Dict]:
        # Вся SQL-грязь, лимиты, джойны остаются здесь или в классе PostgresDB
        rows = await self.pg.load_messages(session_id, limit)
        return [{"role": r["role"], "content": r["content"]} for r in rows]

    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        client_msg_id: str = None,
        sources: Optional[List[Dict]] = None,
    ) -> Optional[Dict]:
        return await self.pg.append_message(
            session_id, role, content, client_msg_id, sources
        )

    async def close_session(self, session_id: str) -> bool:
        return await self.pg.mark_session_inactive(session_id)


class PostgresFeedbackRepository(IFeedbackRepository):
    """Хранение фидбэка в PostgreSQL."""

    def __init__(self, pg_db: PostgresDB):
        self.pg = pg_db

    async def add_feedback(
        self,
        session_id: str,
        user_message_id: Optional[int],
        bot_message_id: Optional[int],
        question: Optional[str],
        answer: Optional[str],
        rating: str,
        comment: Optional[str],
    ) -> int:
        return await self.pg.insert_feedback(
            session_id=session_id,
            user_message_id=user_message_id,
            bot_message_id=bot_message_id,
            question=question,
            answer=answer,
            rating=rating,
            comment=comment,
        )


class RedisMessageCache(IMessageCache):
    """Конкретная реализация для Redis"""
    
    def __init__(self, redis_db: RedisDB):
        self.redis = redis_db

    async def get_messages(self, session_id: str, limit: int) -> Optional[List[Dict]]:
        # Вся логика с пайплайнами, EXISTS, LRANGE живет тут
        return await self.redis.get_messages(session_id, limit)

    async def set_messages(self, session_id: str, messages: List[Dict], limit: int) -> None:
        await self.redis.set_messages(session_id, messages, limit)

    async def append_message(self, session_id: str, msg: Dict, limit: int) -> None:
        await self.redis.append_message(session_id, msg, limit)

    async def delete_session(self, session_id: str) -> None:
        await self.redis.delete_session(session_id)