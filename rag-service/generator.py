import logging
from typing import List, Dict, Optional

from clients import LLMClient

logger = logging.getLogger(__name__)


class Generator:
    """Собирает сообщения для LLM и возвращает ответ на вопрос пользователя."""

    def __init__(self, llm_client: LLMClient):
        # Клиент передаётся снаружи (из app.py), Generator им не владеет
        self._llm = llm_client

    async def generate(
        self,
        question: str,
        contexts: List[str],
        history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        Сформировать промпт из контекстов и истории, запросить ответ у LLM.

        :param question: текущий вопрос пользователя
        :param contexts: список релевантных фрагментов из документов
        :param history: история диалога (роли "user" / "assistant")
        :return: текст ответа от LLM
        """
        # Контекстные фрагменты (без нумерованных меток — список источников
        # формируется и отрисовывается отдельно на стороне backend/frontend)
        ctx_text = "\n\n---\n\n".join(contexts)

        system_prompt = (
            "Ты корпоративный помощник, который:\n"
            "1) Если вопрос является частью общего диалога без необходимости строгого ответа, "
            "отвечай в доброжелательном ключе, продолжая диалог.\n"
            "2) Если вопрос касается внутренних документов, отвечай строго по предоставленному "
            "тексту из внутренних документов компании. Если в тексте нет ответа — скажи об этом "
            "явно, в корпоративном тоне, но не сухо. Отвечай подробно и по делу.\n\n"
            "ВАЖНО: НЕ перечисляй источники в конце ответа — список документов добавляется "
            "автоматически системой. Не пиши «Источники:», «Source [1]», номера в квадратных "
            "скобках или названия документов. Просто дай содержательный ответ на вопрос.\n\n"
            "Отвечай на русском языке.\n\n"
            f"Текст документов для анализа:\n{ctx_text}"
        )

        messages = [{"role": "system", "content": system_prompt}]

        # Добавляем историю диалога, пропуская системные сообщения
        if history:
            for msg in history:
                if msg["role"] in ["user", "assistant"]:
                    messages.append({"role": msg["role"], "content": msg["content"]})

        messages.append({"role": "user", "content": question})
        print(messages)

        return await self._llm.chat(messages)
