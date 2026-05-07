from fastapi import APIRouter, Depends
import logging
import httpx

from schemas.chat import ChatRequest
from services.chat_service import ChatService
from services.sources import build_sources
from core.rag_client import RagClient
from core.dependencies import get_session_service, get_rag_client

logger = logging.getLogger(__name__)
router = APIRouter()


@router.delete("/chat/session/{session_id}")
async def close_session(
    session_id: str,
    chat_service: ChatService = Depends(get_session_service),
):
    """Закрывает сессию: помечает её неактивной в Postgres и удаляет кэш в Redis."""
    await chat_service.close(session_id)
    return {"ok": True, "session_id": session_id}


@router.post("/chat/ask")
async def chat(
    req: ChatRequest,
    chat_service: ChatService = Depends(get_session_service),
    rag: RagClient = Depends(get_rag_client),
):
    # Создаем или получаем сессию
    session_id = req.session_id or await chat_service.create()

    # Достаем историю
    history = await chat_service.get_history(session_id)

    sources: list = []
    try:
        result = await rag.ask(query=req.question, history=history)
        answer = result["answer"]
        sources = build_sources(result.get("retrieved"))

    except httpx.TimeoutException:
        logger.warning("RAG timeout for session: %s", session_id)
        answer = "Бот слишком долго ищет информацию в базе. Пожалуйста, попробуйте переформулировать запрос."
    except httpx.HTTPStatusError as e:
        logger.error("RAG returned %s for session %s", e.response.status_code, session_id)
        if e.response.status_code == 429:
            answer = "Слишком много запросов к модели. Подождите немного и попробуйте снова."
        else:
            answer = "Внутренняя ошибка сервиса знаний. Наши инженеры уже уведомлены."
    except Exception as e:
        logger.exception("RAG unknown failure for session %s", session_id)
        answer = "Извините, сервис временно недоступен."

    # client_msg_id — UUID от фронтенда для идемпотентности
    user_msg = await chat_service.append(
        session_id=session_id,
        role="user",
        content=req.question,
        client_msg_id=req.client_msg_id,
    )
    bot_msg = await chat_service.append(
        session_id=session_id,
        role="assistant",
        content=answer,
        sources=sources,
    )

    return {
        "session_id": session_id,
        "answer": answer,
        "sources": sources,
        "user_message_id": user_msg["id"] if user_msg else None,
        "bot_message_id": bot_msg["id"] if bot_msg else None,
        "user_turn_index": user_msg["turn_index"] if user_msg else None,
        "bot_turn_index": bot_msg["turn_index"] if bot_msg else None,
    }