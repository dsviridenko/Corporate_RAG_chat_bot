from typing import Optional

from repositories.interfaces import IFeedbackRepository


class FeedbackService:
    def __init__(self, repo: IFeedbackRepository):
        self.repo = repo

    async def submit(
        self,
        session_id: str,
        user_message_id: Optional[int],
        bot_message_id: Optional[int],
        question: Optional[str],
        answer: Optional[str],
        rating: str,
        comment: Optional[str],
    ) -> int:
        return await self.repo.add_feedback(
            session_id=session_id,
            user_message_id=user_message_id,
            bot_message_id=bot_message_id,
            question=question,
            answer=answer,
            rating=rating,
            comment=comment,
        )
