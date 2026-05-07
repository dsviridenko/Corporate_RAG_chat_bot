import asyncio
import logging
import httpx
from urllib.parse import urljoin, urlparse, unquote
from pathlib import Path
from psycopg_pool import AsyncConnectionPool
from psycopg.rows import dict_row
import chromadb

from core.config import settings
from core.clients import EmbedClient, OCRClient
from services.pipeline import ChromaIngestPipeline
from services.uploader import ExcelUploader, DocumentUploader



logger = logging.getLogger("SyncWorker")

DOCUMENT_EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".doc", ".ppt", ".html", ".htm",
    ".jpg", ".jpeg", ".png", ".zip", ".csv", ".tsv", ".json", 
    ".xml", ".txt", ".md", ".rtf", ".eml", ".msg", ".xlsx", ".xls"
}

class VectorSyncWorker:
    def __init__(self):
        self.pg_pool = AsyncConnectionPool(settings.postgres_dsn, kwargs={"row_factory": dict_row})
        self.chroma_client = chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)
        
        self.http_client = httpx.AsyncClient(timeout=300.0)
        self.embed_client = EmbedClient(self.http_client)
        self.ocr_client = OCRClient(self.http_client)
        
        self.pipeline = ChromaIngestPipeline(self.chroma_client, self.embed_client)
        
        # Рубильник для событий из БД
        self.db_sync_event = asyncio.Event()

    async def start(self):
        await self.pg_pool.open()
        
    async def stop(self):
        await self.http_client.aclose()
        await self.pg_pool.close()

    async def db_sync_loop(self):
        """Бесконечный цикл, ожидающий сигнал от Бэкенда"""
        logger.info("DB Sync Loop started. Waiting for webhooks...")
        self.db_sync_event.set() # Проверка при старте
        
        while True:
            await self.db_sync_event.wait()
            self.db_sync_event.clear()
            
            more_work = True
            while more_work:
                try:
                    more_pages = await self.sync_db_pages()
                    more_links = await self.sync_db_links()
                    more_work = more_pages or more_links
                except Exception as e:
                    logger.error("Error in DB sync: %s", e)
                    await asyncio.sleep(5)
                    more_work = False

    # --- ЛОГИКА ДЛЯ БД (Сценарий А) ---
    async def sync_db_pages(self) -> bool:
        async with self.pg_pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT * FROM parsed_pages WHERE sync_status = 'pending' LIMIT 10 FOR UPDATE SKIP LOCKED")
                pages = await cur.fetchall()
                if not pages: return False
                
                await cur.execute("UPDATE parsed_pages SET sync_status = 'processing' WHERE id = ANY(%s)", ([p['id'] for p in pages],))
                await conn.commit()

        for page in pages:
            try:
                meta = {
                    "source": page['source_url'],
                    "page_title": page['title'],
                    "type": "site_document",
                    "processed_at": page['updated_at'].isoformat()

                }
                await self.pipeline.process_text_and_save(page['content'], meta)
                await self._set_pg_status("parsed_pages", page['id'], "success")
            except Exception as e:
                logger.error("Failed to sync page %s: %s", page['source_url'], e)
                await self._set_pg_status("parsed_pages", page['id'], "error")
        return True

    async def sync_db_links(self) -> bool:
        async with self.pg_pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT * FROM parsed_links WHERE sync_status = 'pending' LIMIT 5 FOR UPDATE SKIP LOCKED")
                links = await cur.fetchall()
                if not links: return False
                
                await cur.execute("UPDATE parsed_links SET sync_status = 'processing' WHERE id = ANY(%s)", ([l['id'] for l in links],))
                await conn.commit()

        doc_uploader = DocumentUploader(self.ocr_client, self.pipeline)
        
        for link in links:
            try:
                # 1. Скачиваем
                raw_url = link['link_url'].strip()

                # 1. Формируем URL для скачивания
                # Если ссылка уже абсолютная - берем её как есть
                if raw_url.startswith(("http://", "https://")):
                    file_url = raw_url
                else:
                    # Защита: если относительная ссылка случайно записалась без начального слеша (upload/...)
                    if not raw_url.startswith("/"):
                        raw_url = "/" + raw_url
                    file_url = urljoin(settings.base_site_url, raw_url)

                # 2. Умное извлечение имени файла
                # urlparse отбросит возможные GET-параметры (?version=2)
                # unquote расшифрует кириллицу и пробелы (например, %20 превратит в пробел)
                parsed_url = urlparse(file_url)
                clean_path = unquote(parsed_url.path)

                # Безопасно достаем имя файла в конце пути
                filename = Path(clean_path).name or f"document_{link['id']}.pdf"
                
                # Добавляем префикс db_sync_, чтобы локальный сканер их игнорировал
                local_path = settings.upload_dir / f"db_sync_{link['id']}_{filename}"
                
                logger.info(f"Downloading DB link: {file_url}")
                async with self.http_client.stream("GET", file_url) as response:
                    response.raise_for_status()
                    with open(local_path, "wb") as f:
                        async for chunk in response.aiter_bytes():
                            f.write(chunk)

                # 2. Обрабатываем (is_db_sync=True удалит файл после обработки)
                meta = {
                    "source": file_url, 
                    "link_text": link['link_text'],
                    "link_url": link['link_url'],
                    "type": "site_document",
                    "processed_at": link['updated_at'].isoformat()
                    }
                await doc_uploader.process_file(local_path, is_db_sync=True, db_metadata=meta)
                
                await self._set_pg_status("parsed_links", link['id'], "success")
            except Exception as e:
                logger.error("Failed to sync link %s: %s", file_url, e)
                await self._set_pg_status("parsed_links", link['id'], "error")
        return True

    async def _set_pg_status(self, table: str, row_id: int, status: str):
        async with self.pg_pool.connection() as conn:
            await conn.execute(f"UPDATE {table} SET sync_status = %s WHERE id = %s", (status, row_id))

    # --- ЛОГИКА ДЛЯ ЛОКАЛЬНОЙ ПАПКИ (Сценарий Б) ---
    async def scan_local_directory(self) -> dict:
        """Метод вызывается только вручную через API"""
        logger.info("Manual scan of local upload directory triggered.")
        
        # Игнорируем файлы, которые качаются из БД (префикс db_sync_)
        files =[p for p in settings.upload_dir.iterdir() if p.is_file() and not p.name.startswith("db_sync_")]
        if not files:
            return {"status": "success", "message": "No files found in uploads directory"}

        qa_files =[p for p in files if p.name == "QA_base.xlsx"]
        doc_files =[p for p in files if p.suffix.lower() in DOCUMENT_EXTENSIONS and p.name != "QA_base.xlsx"]

        results = {"qa_processed": 0, "docs_processed": 0}

        if qa_files:
            excel_uploader = ExcelUploader(self.chroma_client, self.embed_client)
            for f in sorted(qa_files):
                await excel_uploader.process_file(f)
                results["qa_processed"] += 1

        if doc_files:
            doc_uploader = DocumentUploader(self.ocr_client, self.pipeline)
            for f in sorted(doc_files):
                # is_db_sync=False означает, что файл переместится в /processed
                await doc_uploader.process_file(f, is_db_sync=False)
                results["docs_processed"] += 1

        return {"status": "success", "details": results}