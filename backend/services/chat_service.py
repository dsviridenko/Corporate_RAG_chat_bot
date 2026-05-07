import uuid
from typing import List
from core.config import settings

from repositories.interfaces import IMessageRepository, IMessageCache

class ChatService:
    def __init__(self, repo: IMessageRepository, cache: IMessageCache):
        self.repo = repo
        self.cache = cache

    async def create(self) -> str:
        sid = uuid.uuid4().hex
        await self.repo.create_session(sid)
        return sid

    async def close(self, session_id: str) -> bool:
        """Помечает сессию неактивной в БД и удаляет её кэш."""
        changed = await self.repo.close_session(session_id)
        await self.cache.delete_session(session_id)
        return changed

    async def get_history(self, session_id: str, limit: int = None) -> List[dict]:
        if limit is None:
            limit = settings.max_history_messages
            
        cached_messages = await self.cache.get_messages(session_id, limit)
        if cached_messages is not None:
            return cached_messages

        messages = await self.repo.load_last_messages(session_id, limit)

        if messages:
            await self.cache.set_messages(session_id, messages, limit)

        return messages

    async def append(
        self,
        session_id: str,
        role: str,
        content: str,
        client_msg_id: str = None,
        sources: list | None = None,
    ) -> dict | None:
        row = await self.repo.append_message(session_id, role, content, client_msg_id, sources)

        limit = settings.max_history_messages
        await self.cache.append_message(
            session_id,
            {"role": role, "content": content},
            limit
        )
        return row