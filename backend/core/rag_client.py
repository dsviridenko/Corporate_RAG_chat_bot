import httpx
import logging
from typing import Any, Dict, List, Optional

from core.config import settings

logger = logging.getLogger(__name__)

class RagClient:
    def __init__(self, base_url: str, timeout: float = 30.0):
        self.base_url = base_url
        self.timeout = timeout
        self.client: Optional[httpx.AsyncClient] = None

    async def init(self):
        if self.client is None:
            limits = httpx.Limits(max_connections=100, max_keepalive_connections=20)
            self.client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                limits=limits
            )

    async def close(self):
        if self.client:
            await self.client.aclose()

    async def ask(
        self,
        query: str,
        history: List[Dict[str, Any]],
        n_results: int = 5,
    ) -> Dict[str, Any]:

        if not self.client:
            raise RuntimeError("RagClient not initialized")

        payload = {
            "query": query,
            "history": history,
            "n_results": n_results,
        }

        try:
            response = await self.client.post("/rag", json=payload)
            response.raise_for_status()
            
            data = response.json()
            return {
                "answer": data.get("answer"),
                "retrieved": data.get("retrieved"),
            }
        except httpx.HTTPStatusError as e:
            logger.error("RAG HTTP error [%s]: %s", e.response.status_code, e.response.text)
            raise
        except Exception as e:
            logger.error("RAG connection/timeout error: %s", e)
            raise

rag_client = RagClient(base_url=settings.rag_url, timeout=settings.request_timeout)