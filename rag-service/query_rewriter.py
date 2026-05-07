import logging
from typing import List, Dict, Optional

from clients import LLMClient

logger = logging.getLogger(__name__)


class QueryRewriter:
    """Перефразирует запрос в автономный (без местоимений) для векторного поиска."""

    REWRITE_SYSTEM_PROMPT = """
    Ты — ИИ-помощник, оптимизирующий поисковые запросы.
    Тебе будет дана история диалога и новый вопрос пользователя.
    Твоя задача — переписать новый вопрос так, чтобы он стал понятным без контекста истории (заменить местоимения на существительные).
    Если вопрос уже понятен сам по себе, просто верни его как есть.
    НЕ ОТВЕЧАЙ на вопрос. Верни ТОЛЬКО переформулированный текст вопроса.
    """

    def __init__(self, llm_client: LLMClient):
        self._llm = llm_client

    async def rewrite(self, query: str, dialog_history: Optional[List[Dict[str, str]]]) -> str:
        """
        Переформулировать запрос с учётом истории.
        При пустой истории возвращает запрос без изменений.
        При ошибке LLM возвращает исходный запрос — пайплайн не ломается.
        """
        dialog_history_text = "История диалога пустая. Переформулируй текущий запрос"
        if dialog_history:
            # Форматируем историю для промпта
            dialog_history_text = "\n".join(
                [f"{msg['role'].capitalize()}: {msg['content']}" for msg in dialog_history]
            )

        user_prompt = (
            f"История диалога:\n{dialog_history_text}\n\n"
            f"Текущий вопрос: {query}\n\n"
            f"Переформулированный автономный запрос:"
        )

        messages = [
            {"role": "system", "content": self.REWRITE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        try:
            # temperature=0.0 — детерминированный результат для поискового запроса
            rewritten_query = await self._llm.chat(messages, temperature=0.0)

            rewritten_query = rewritten_query.strip().strip('"\'')

            if rewritten_query:
                logger.info("Переформулирован запрос: '%s' → '%s'", query, rewritten_query)
                return rewritten_query
            return query

        except Exception as e:
            # Возвращаем исходный запрос
            logger.warning("Ошибка перефразирования (%s). Используем исходный запрос: %s", e, query)
            return query
