import datetime
import hashlib
import logging
from pathlib import Path
import pandas as pd
import chromadb

from core.config import settings
from core.clients import EmbedClient, OCRClient
from services.pipeline import ChromaIngestPipeline

logger = logging.getLogger(__name__)

class ExcelUploader:
    def __init__(self, chroma_client: chromadb.HttpClient, embed_client: EmbedClient):
        self.embed_client = embed_client
        self.collection = chroma_client.get_or_create_collection(
            name=settings.collection_name,
            metadata={"hnsw:space": "cosine"}
        )

    async def process_file(self, file_path: Path):
        logger.info("Processing FAQ Excel: %s", file_path.name)
        try:
            # Чтение (синхронно через pandas)
            sheets = pd.read_excel(file_path, sheet_name=None)
            dfs = []
            CATEGORY_MAPPING = {"КПЭ": "kpe", "Награды": "rewards", "Наградная политика": "rewards"}
            
            for name, df in sheets.items():
                df = df.iloc[:, :2].copy()
                df.columns = ["question", "answer"]
                clean_name = name.strip()
                df["category"] = CATEGORY_MAPPING.get(clean_name, clean_name)
                dfs.append(df)
            
            result = pd.concat(dfs, ignore_index=True)
            result["answer"] = result["answer"].fillna("")
            result = result.dropna(subset=["question"])
            
            # Фиксируем время обработки файла
            processed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

            total = len(result)
            for start in range(0, total, settings.batch_size):
                batch = result.iloc[start: start + settings.batch_size]
                questions = batch["question"].astype(str).tolist()
                answers = batch["answer"].astype(str).tolist()
                categories = batch["category"].astype(str).tolist()
                
                # Запрашиваем эмбеддинги
                embeddings = await self.embed_client.get_embeddings(questions, prefix="search_query: ")
                
                ids = [hashlib.md5(f"{file_path.name}_{q}".encode()).hexdigest() for q in questions]
                # source — URL, по которому файл доступен после переноса в /uploads/processed/
                # (frontend nginx раздаёт эту папку через location /uploads/)
                source_url = f"/uploads/processed/{file_path.name}"
                metadatas = [
                    {
                        "question": q,
                        "answer": a,
                        "category": c,
                        "source": source_url,
                        "link_text": file_path.name,
                        "type": "local_document",
                        "processed_at": processed_at
                    }
                    for q, a, c in zip(questions, answers, categories)
                ]
                
                self.collection.upsert(ids=ids, embeddings=embeddings, documents=answers, metadatas=metadatas)
                logger.info(f"FAQ Batch {start}-{start+len(batch)} indexed.")

            self._move(file_path, "processed")
        except Exception as e:
            logger.error("Failed Excel %s: %s", file_path.name, e)
            self._move(file_path, "error")

    def _move(self, file_path: Path, status: str):
        dest_dir = file_path.parent / status
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / file_path.name
        file_path.rename(dest)


class DocumentUploader:
    def __init__(self, ocr_client: OCRClient, pipeline: ChromaIngestPipeline):
        self.ocr = ocr_client
        self.pipeline = pipeline

    async def process_file(self, file_path: Path, is_db_sync: bool = False, db_metadata: dict = None):
        """
        is_db_sync: Флаг. Если True - файл скачан из БД, его надо удалить после обработки.
                    Если False - это локальный ручной файл, его переносим в processed/.
        """
        logger.info("Processing Document: %s", file_path.name)
        try:
            # 1. OCR (Конвертация в Markdown)
            markdown = await self.ocr.extract_markdown(str(file_path), file_path.name)
            if not markdown.strip():
                raise ValueError("OCR returned empty text")

            # 2. Передача в единый Pipeline (Чанкинг -> Вектора -> Chroma)
            # Для локальных файлов source — URL, по которому frontend nginx
            # отдаст файл из /uploads/processed/ (см. frontend/nginx.conf).
            meta = db_metadata \
            or {
                "source": f"/uploads/processed/{file_path.name}",
                "link_text": file_path.name,
                "type": "local_document",
                "processed_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
                }
            
            chunks_count = await self.pipeline.process_text_and_save(markdown, meta)
            
            logger.info("Saved %d chunks for %s", chunks_count, file_path.name)

            # 3. Управление файлом
            if is_db_sync:
                file_path.unlink() # Скачанный из БД кэш удаляем
            else:
                dest = settings.upload_dir / "processed" / file_path.name
                file_path.rename(dest)

        except Exception as e:
            logger.error("Error processing %s: %s", file_path.name, e)
            if not is_db_sync:
                dest = settings.upload_dir / "error" / file_path.name
                file_path.rename(dest)
            raise e