from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.security.api_key import APIKeyHeader
from starlette.status import HTTP_403_FORBIDDEN

from core.config import settings
from schemas.ingest import Page, BatchPageIngestRequest
from services.ingest_service import IngestService
from core.dependencies import get_ingest_service

import logging
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=True)

def verify_api_key(api_key: str = Security(api_key_header)):
    if api_key != settings.ingest_api_key:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN, 
            detail="Invalid API Key"
        )
    return api_key

# Эндпоинт для одной страницы
@router.post("/ingest")
async def ingest_single(
    page: Page, 
    service: IngestService = Depends(get_ingest_service),
    api_key: str = Depends(verify_api_key)
):
    return await service.ingest(page)

# Эндпоинт для батча
@router.post("/ingest/batch")
async def ingest_batch(
    payload: BatchPageIngestRequest,
    service: IngestService = Depends(get_ingest_service),
    api_key: str = Depends(verify_api_key)
):
    try:
        return await service.process_batch(payload)
    except Exception as e:
        logger.exception("Batch processing failed critically")
        raise HTTPException(
            status_code=500, 
            detail="Internal server error during batch processing"
            )