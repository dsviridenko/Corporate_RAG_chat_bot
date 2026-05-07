import logging

from fastapi import APIRouter, Depends

from schemas.feedback import FeedbackRequest
from services.feedback_service import FeedbackService
from core.dependencies import get_feedback_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/feedback")
async def submit_feedback(
    req: FeedbackRequest,
    service: FeedbackService = Depends(get_feedback_service),
):
    feedback_id = await service.submit(
        session_id=req.session_id,
        user_message_id=req.user_message_id,
        bot_message_id=req.bot_message_id,
        question=req.question,
        answer=req.answer,
        rating=req.rating,
        comment=req.comment,
    )
    return {"id": feedback_id, "ok": True}
