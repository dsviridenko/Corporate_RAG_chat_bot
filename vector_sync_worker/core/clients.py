import httpx
import chromadb
import logging
from core.config import settings

logger = logging.getLogger(__name__)


class EmbedClient:
    def __init__(self, client: httpx.AsyncClient):
        self.http = client

    async def get_embeddings(self, texts: list[str], prefix: str = "search_document: ") -> list[list[float]]:
        url = f"{settings.embed_service_url.rstrip('/')}/api/embed"
        processed_texts =[f"{prefix}{t}" for t in texts]
        resp = await self.http.post(url, json={"model": settings.embed_model_name, "input": processed_texts})
        resp.raise_for_status()
        return resp.json()["embeddings"]


class OCRClient:
    def __init__(self, client: httpx.AsyncClient):
        self.http = client

    async def extract_markdown(self, file_path: str, filename: str) -> str:
        url = f"{settings.ocr_service_url.rstrip('/')}/convert/upload"
        with open(file_path, "rb") as f:
            files = {"file": (filename, f)}
            resp = await self.http.post(url, files=files)
            resp.raise_for_status()
            return resp.json().get("content", "")