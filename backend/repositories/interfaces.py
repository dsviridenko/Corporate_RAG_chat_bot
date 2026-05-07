from abc import ABC, abstractmethod
from typing import List, Dict, Optional

class IMessageRepository(ABC):
    """Интерфейс для постоянного хранилища (База данных)"""
    
    @abstractmethod
    async def create_session(self, session_id: str) -> None:
        pass

    @abstractmethod
    async def load_last_messages(self, session_id: str, limit: int) -> List[Dict]:
        pass

    @abstractmethod
    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        client_msg_id: str = None,
        sources: Optional[List[Dict]] = None,
    ) -> Optional[Dict]:
        """Возвращает {id, turn_index} вставленной (или уже существовавшей) записи."""
        pass

    @abstractmethod
    async def close_session(self, session_id: str) -> bool:
        """Помечает сессию как неактивную. Возвращает True если строка изменилась."""
        pass


class IFeedbackRepository(ABC):
    """Хранилище пользовательской обратной связи."""

    @abstractmethod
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
        pass


class IMessageCache(ABC):
    """Интерфейс для быстрого хранилища (Кэш)"""
    
    @abstractmethod
    async def get_messages(self, session_id: str, limit: int) -> Optional[List[Dict]]:
        """Должен вернуть None при Cache Miss, и список (даже пустой) при Cache Hit"""
        pass

    @abstractmethod
    async def set_messages(self, session_id: str, messages: List[Dict], limit: int) -> None:
        pass

    @abstractmethod
    async def append_message(self, session_id: str, msg: Dict, limit: int) -> None:
        pass

    @abstractmethod
    async def delete_session(self, session_id: str) -> None:
        pass