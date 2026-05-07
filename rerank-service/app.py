# rerank-service/app.py
import logging
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any
from reranker import LocalReranker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Rerank Service")

reranker: LocalReranker = None

class Candidate(BaseModel):
    text: str
    meta: dict = {}
    distance: float = 0.0

class RerankRequest(BaseModel):
    query: str
    candidates: List[Candidate]
    top_k: int = 5

@app.on_event("startup")
async def startup():
    global reranker
    reranker = LocalReranker()
    logger.info("Rerank model loaded")

@app.on_event("shutdown")
async def shutdown():
    global reranker
    if reranker:
        reranker.shutdown()

@app.post("/api/rerank")
async def rerank_endpoint(req: RerankRequest):
    try:
        candidates = [c.dict() for c in req.candidates]
        results = await reranker.rerank(req.query, candidates, top_k=req.top_k)
        return {"results": results}
    except Exception:
        logger.exception("Rerank failed")
        raise HTTPException(status_code=500, detail="Rerank internal error")
