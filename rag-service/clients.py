import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import chromadb

from config import settings

logger = logging.getLogger(__name__)


class LLMClient:
    """Клиент для LLM-сервиса. Используется Generator и QueryRewriter совместно."""

    def __init__(self):
        # Заголовок авторизации формируется один раз
        headers = {}
        if settings.api_key:
            headers["Authorization"] = f"Bearer {settings.api_key}"
        try:
            self._client = httpx.AsyncClient(
                timeout=settings.request_timeout,
                headers=headers,
            )
        except Exception as e:
            print(e)
        self._url = settings.llm_url
        self._model = settings.llm_model_name

    # Параметры retry при 429 (rate limit)
    _MAX_RETRIES = 5
    _BASE_DELAY = 1.0    # начальная задержка в секундах
    _MAX_DELAY = 30.0    # максимальная задержка

    async def chat(self, messages: list, **kwargs) -> str:
        """
        Отправить запрос к LLM и вернуть текст ответа.

        Дополнительные параметры (например temperature=0.0) передаются
        напрямую в тело запроса через **kwargs.

        При получении 429 (rate limit) — автоматический retry
        с экспоненциальной задержкой (1с → 2с → 4с → 8с → 16с, макс. 30с).

        Поддерживаемые форматы ответа:
          - OpenAI-совместимый (OpenRouter, vLLM): data["choices"][0]["message"]["content"]
          - Ollama native: data["message"]["content"]
        """
        payload = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            **kwargs,
        }

        for attempt in range(self._MAX_RETRIES):
            try:
                response = await self._client.post(self._url, json=payload)
                response.raise_for_status()
                data = response.json()

                # OpenAI-совместимый формат
                if "choices" in data:
                    return data["choices"][0]["message"]["content"]

                # Ollama-совместимый формат
                return data.get("message", {}).get("content", "")

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    # Экспоненциальная задержка: 1, 2, 4, 8, 16... но не больше _MAX_DELAY
                    delay = min(self._BASE_DELAY * (2 ** attempt), self._MAX_DELAY)
                    logger.info("LLM rate limit. Причина: %s", e.response.text)
                    logger.warning(
                        "LLM rate limit (429), попытка %d/%d, ждём %.1f сек...",
                        attempt + 1, self._MAX_RETRIES, delay,
                    )
                    await asyncio.sleep(delay)
                    continue

                # Все остальные HTTP-ошибки — пробрасываем сразу
                logger.error("LLM вернул ошибку %s: %s", e.response.status_code, e.response.text)
                raise

            except httpx.RequestError as e:
                logger.error("Ошибка соединения с LLM (%s): %s", self._url, e)
                raise

        # Исчерпаны все попытки — прокидываем ошибку
        raise httpx.HTTPStatusError(
            f"LLM rate limit: исчерпаны все {self._MAX_RETRIES} попыток",
            request=response.request,
            response=response,
        )

    async def close(self):
        """Закрыть пул соединений."""
        await self._client.aclose()


class EmbedClient:
    """Клиент для embed-service (Ollama /api/embeddings). Используется Retriever."""

    def __init__(self):
        self._client = httpx.AsyncClient(timeout=settings.request_timeout)
        base_url = settings.embed_url.rstrip('/')
        self._url = f"{base_url}/api/embeddings"
        self._model = settings.embed_model_name

    async def embed(self, text: str) -> list:
        """Получить векторное представление (эмбеддинг) для заданного текста."""
        payload = {"model": self._model, "prompt": text}

        try:
            response = await self._client.post(self._url, json=payload)
            response.raise_for_status()
            return response.json().get("embedding")
        except httpx.HTTPStatusError as e:
            logger.error("Embed-service вернул ошибку %s: %s", e.response.status_code, e.response.text)
            raise
        except httpx.RequestError as e:
            logger.error("Ошибка соединения с embed-service (%s): %s", self._url, e)
            raise

    async def close(self):
        """Закрыть пул соединений."""
        await self._client.aclose()


class RerankClient:
    """
    Клиент для rerank-service.

    При любой ошибке возвращает исходный список кандидатов,
    чтобы сбой rerankera не ронял весь RAG-пайплайн.
    """

    def __init__(self):
        self._client = httpx.AsyncClient(timeout=settings.request_timeout)
        self._url = settings.rerank_url

    async def rerank(self, query: str, candidates: list, top_k: int = 5) -> list:
        """
        Переранжировать кандидатов по релевантности к запросу.
        При ошибке возвращает исходный список без изменений.
        """
        if not candidates:
            return []

        payload = {"query": query, "candidates": candidates, "top_k": top_k}

        try:
            response = await self._client.post(self._url, json=payload)
            response.raise_for_status()
            results = response.json().get("results")

            if results is None:
                logger.warning("rerank-service не вернул поле 'results', используем исходных кандидатов")
                return candidates

            return results

        except Exception as e:
            # Логируем и возвращаем оригинал
            logger.exception("Ошибка вызова rerank-service (%s), возвращаем исходных кандидатов", e)
            return candidates

    async def close(self):
        """Закрыть пул соединений."""
        await self._client.aclose()


class ChromaDBClient:
    """
    Обёртка над синхронным chromadb.HttpClient с пулом потоков.

    Синхронный клиент Chroma оборачивается в ThreadPoolExecutor,
    чтобы не блокировать asyncio event loop при каждом запросе к базе.
    """

    _MAX_WORKERS = 5

    def __init__(self):
        self._executor = ThreadPoolExecutor(max_workers=self._MAX_WORKERS)

        _client = chromadb.HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
        )
        # Коллекция загружается один раз при старте и переиспользуется
        self.collection = _client.get_or_create_collection(
            name=settings.collection_name,
            metadata={"hnsw:space": "cosine"}  # можно задать метаданные при создании
        )


    async def query(self, **kwargs) -> dict:
        """
        Выполнить collection.query(**kwargs) в пуле потоков.

        Все стандартные параметры chromadb (query_embeddings, n_results,
        where, include и др.) передаются как есть через **kwargs.
        """
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(
                self._executor,
                lambda: self.collection.query(**kwargs),
            )
        except Exception as e:
            logger.error("Ошибка запроса к ChromaDB: %s", e)
            raise

    def close(self):
        """Остановить пул потоков."""
        self._executor.shutdown(wait=False)
