"""
RAG Service — основной FastAPI-сервис.

Жизненный цикл (lifespan):
  1. Создаём все HTTP/DB-клиенты (открываются пулы соединений)
  2. Передаём клиенты в сервисные классы через конструктор
  3. Сервис работает
  4. При завершении корректно закрываем все клиенты
"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List, Dict

from clients import LLMClient, EmbedClient, RerankClient, ChromaDBClient
from retriever import Retriever
from generator import Generator
from reranker import Reranker
from query_rewriter import QueryRewriter
from config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Хранилище синглтонов: клиенты и сервисы живут здесь всё время работы приложения
resources = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Инициализация и завершение работы приложения."""
    logger.info("Инициализация RAG-компонентов...")

    # Шаг 1: создаём клиенты — открываются пулы соединений
    llm_client    = LLMClient()
    embed_client  = EmbedClient()
    rerank_client = RerankClient()
    chroma_client = ChromaDBClient()  # sync client + ThreadPoolExecutor(max_workers=5)

    # Шаг 2: внедряем клиенты в сервисные классы
    resources["retriever"]      = Retriever(embed_client, chroma_client)
    resources["generator"]      = Generator(llm_client)
    resources["reranker"]       = Reranker(rerank_client)
    resources["query_rewriter"] = QueryRewriter(llm_client)

    # Шаг 3: сохраняем ссылки на клиенты для корректного закрытия при завершении
    resources["_llm_client"]    = llm_client
    resources["_embed_client"]  = embed_client
    resources["_rerank_client"] = rerank_client
    resources["_chroma_client"] = chroma_client

    yield  # сервис работает

    # Шаг 4: закрываем все пулы соединений
    logger.info("Завершение работы, закрытие соединений...")
    await resources["_llm_client"].close()
    await resources["_embed_client"].close()
    await resources["_rerank_client"].close()
    resources["_chroma_client"].close()  # sync метод
    resources.clear()


app = FastAPI(title="RAG Service", lifespan=lifespan)


class QueryPayload(BaseModel):
    query: str
    n_results: int = Field(default=5, ge=1, le=10)
    history: Optional[List[Dict[str, str]]] = None


@app.post("/rag")
async def rag_endpoint(payload: QueryPayload):
    """Основной эндпоинт RAG: Поиск → Реранк → Генерация."""
    try:
        retriever     = resources["retriever"]
        generator     = resources["generator"]
        reranker      = resources["reranker"]
        query_rewriter = resources["query_rewriter"]
        
        print("Запрос для переформулирования")
        # 0. Перефразируем запрос с учётом истории (убираем местоимения)
        search_query = await query_rewriter.rewrite(payload.query, payload.history)

        print(search_query)

        print("Настройки поиска", settings.n_results, settings.fetch_multiplier)
        # 1. Векторный поиск в ChromaDB
        hits = await retriever.query(
            search_query,
            n_results=settings.n_results * settings.fetch_multiplier,
        )

        print(hits)

        # 2. Переранжирование (если есть результаты)
        if hits and reranker:
            hits = await reranker.rerank(search_query, hits, top_k=payload.n_results)

        # 3. Формируем контекст для генератора
        if not hits:
            logger.info("Документы не найдены, используем заглушку.")
            contexts = ["В документах нет информации об этом."]
        else:
            contexts = [h["text"] for h in hits]

        # 4. Генерация ответа (передаём оригинальный запрос, не перефразированный)
        answer = await generator.generate(payload.query, contexts, payload.history)

        if answer == '' or answer is None:
            print(1)
        else:
            print(answer)

        return {
            "answer": answer,
            "retrieved": hits,
            "rewritten_query": search_query if search_query != payload.query else None,
        }

    except Exception as e:
        logger.error("Ошибка в RAG-пайплайне: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal processing error")


@app.get("/health")
async def health():
    return {"status": "ok", "docs_count": resources["retriever"].collection.count()}
