import logging
from schemas.ingest import Page, BatchPageIngestRequest
from db.postgres import PostgresDB
from core.config import settings
import httpx
import asyncio

logger = logging.getLogger(__name__)

class IngestService:
    def __init__(self, pg: PostgresDB):
        self.pg = pg

    def _notify_worker(self):
        """Фоновая отправка сигнала воркеру (Fire-and-Forget)"""
        if not settings.worker_webhook_url:
            return

        async def _send_ping():
            try:
                # Таймаут 2 сек. Если воркер занят или лежит - просто игнорируем, 
                # воркер все равно прочитает БД, когда освободится.
                async with httpx.AsyncClient() as client:
                    await client.post(settings.worker_webhook_url, timeout=2.0)
            except Exception as e:
                logger.debug("Could not notify vector-sync-worker: %s", e)

        asyncio.create_task(_send_ping())


    async def ingest(self, page: Page) -> dict:
        """Обработка одной страницы"""
        links =[{"doc_name": l.doc_name, "url": l.url} for l in page.links]

        page_id = await self.pg.upsert_parsed_page(
            source_url=page.source_url,
            title=page.title or "",
            content=page.content,
            links=links,
        )
        return {"source_url": page.source_url, "page_id": page_id, "status": "ok"}

    async def process_batch(self, payload: BatchPageIngestRequest) -> dict:
        """Последовательная обработка батча (без параллельности)"""
        
        successes = []
        errors =[]

        # Строгий последовательный цикл: обрабатываем по 1 документу за раз,
        # используя всего 1 коннект к БД.
        for page in payload.pages:
            try:
                result = await self.ingest(page)
                successes.append(result)
            except Exception as e:
                logger.error("Ingest failed for url=%s: %s", page.source_url, e)
                errors.append({
                    "source_url": page.source_url, 
                    "status": "error", 
                    "error": str(e)
                })

        logger.info(
            "Batch ingest complete: %d successes, %d errors", 
            len(successes), 
            len(errors)
        )

        if successes:
            self._notify_worker()

        return {
            "processed": len(successes),
            "failed": len(errors),
            "results": successes,
            "errors": errors,
        }