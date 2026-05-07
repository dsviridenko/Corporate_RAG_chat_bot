from typing import Literal, Optional

from pydantic import BaseModel, Field


class FeedbackRequest(BaseModel):
    session_id: str
    user_message_id: Optional[int] = None
    bot_message_id: Optional[int] = None
    question: Optional[str] = None
    answer: Optional[str] = None
    rating: Literal["helpful", "not_helpful"]
    comment: Optional[str] = Field(default=None, max_length=4000)
