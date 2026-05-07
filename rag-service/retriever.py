import logging
from typing import List, Dict, Any

from clients import EmbedClient, ChromaDBClient

logger = logging.getLogger(__name__)


class Retriever:
    """Переводит запрос в вектор и выполняет поиск по ChromaDB."""

    def __init__(self, embed_client: EmbedClient, chroma_client: ChromaDBClient):
        self._embed = embed_client
        self._chroma = chroma_client

    @property
    def collection(self):
        """Прямой доступ к коллекции — нужен для эндпоинта /health (.count())."""
        return self._chroma.collection

    async def embed(self, text: str) -> List[float]:
        """Делегирует получение эмбеддинга в EmbedClient."""
        return await self._embed.embed(text)

    async def query(
        self,
        query_text: str,
        n_results: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Найти релевантные документы в ChromaDB для заданного запроса.

        :param query_text: текст запроса
        :param n_results: количество результатов
        """
        # Префикс обязателен для корректной работы модели Frida
        processed_query = f"search_query: {query_text}"
        q_emb = await self.embed(processed_query)

        # Запрос выполняется в пуле потоков внутри ChromaDBClient
        results = await self._chroma.query(
            query_embeddings=[q_emb],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )

        return self._parse_results(results)

    def _parse_results(self, results: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Преобразует сырой ответ Chroma в плоский список документов."""
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]

        print(f"--- [DEBUG RETRIEVER] ---")
        print(f"Found: {len(docs)}")

        return [
            {"text": doc, "meta": meta, "distance": dist}
            for doc, meta, dist in zip(docs, metas, dists)
        ]
