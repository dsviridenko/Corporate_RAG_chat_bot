# rerank-service/reranker.py
import os
import logging
from typing import List, Dict, Any, Optional
from sentence_transformers import CrossEncoder
import concurrent.futures
import asyncio

logger = logging.getLogger(__name__)

class LocalReranker:
    def __init__(self,
                 model_dir: Optional[str] = None,
                 batch_size: int = 32,
                 device: Optional[str] = None):
        """
        model_dir: локальная папка с моделью (копируем/запекаем в /app/model при сборке Docker)
        device: 'cpu' или 'cuda' (если None, по-умолчанию 'cpu')
        """
        # Читаем путь: параметр -> env -> дефолт
        self.model_dir = model_dir or os.getenv("RERANKER_LOCAL_MODEL") or os.getenv("MODEL_PATH") or "/app/model"
        self.batch_size = int(os.getenv("RERANKER_BATCH", str(batch_size)))

        # Явно по-умолчанию ставим cpu
        env_device = device or os.getenv("RERANKER_DEVICE")
        self.device = env_device if env_device else "cpu"

        model_kwargs = {}
        if self.device:
            model_kwargs["device"] = self.device

        logger.info(f"Loading cross-encoder from {self.model_dir} device={self.device}")
        if not os.path.exists(self.model_dir):
            raise RuntimeError(f"Reranker model directory not found: {self.model_dir}. "
                               f"Make sure the model was baked into the image or mounted at runtime.")

        # CrossEncoder поддерживает device параметр (cpu/cuda)
        try:
            self._model = CrossEncoder(self.model_dir, **model_kwargs)
        except Exception as e:
            logger.exception("Failed to load CrossEncoder model")
            raise

        # Executor для неблокирующего предсказания
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)

    async def _predict(self, pairs: List[List[str]]) -> List[float]:
        loop = asyncio.get_running_loop()
        def _fn():
            return self._model.predict(pairs, batch_size=self.batch_size)
        scores = await loop.run_in_executor(self._executor, _fn)
        try:
            return scores.tolist()
        except Exception:
            return list(scores)

    async def rerank(self, query: str, candidates: List[Dict[str, Any]], top_k: int = 5) -> List[Dict[str, Any]]:
        if not candidates:
            return []
        pairs = [[query, c["text"]] for c in candidates]
        chunk_size = max(1, self.batch_size * 4)
        scores = []
        for i in range(0, len(pairs), chunk_size):
            chunk = pairs[i:i+chunk_size]
            sc = await self._predict(chunk)
            scores.extend(sc)
        scored = []
        for c, s in zip(candidates, scores):
            item = {
                "text": c.get("text"),
                "meta": c.get("meta", {}),
                "distance": c.get("distance", 0.0),
                "reranker_score": float(s)
            }
            scored.append(item)
        scored.sort(key=lambda x: x["reranker_score"], reverse=True)
        return scored[:min(top_k, len(scored))]

    def shutdown(self):
        try:
            self._executor.shutdown(wait=True)
        except Exception:
            pass
