import logging
from typing import List, Dict, Any

from clients import RerankClient

logger = logging.getLogger(__name__)


class Reranker:
    """
    Делегирует переранжирование в RerankClient.
    Вся логика HTTP-запросов и обработки ошибок находится в клиенте.
    """

    def __init__(self, rerank_client: RerankClient):
        self._client = rerank_client

    async def rerank(
        self, query: str, candidates: List[Dict[str, Any]], top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """Переранжировать кандидатов. При ошибке возвращает исходный список."""
        return await self._client.rerank(query, candidates, top_k)
