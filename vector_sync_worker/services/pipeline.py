import hashlib
import logging
from langchain_text_splitters import RecursiveCharacterTextSplitter
import chromadb

from core.config import settings
from core.clients import EmbedClient

logger = logging.getLogger(__name__)

class ChromaIngestPipeline:
    def __init__(self, chroma_client: chromadb.HttpClient, embed_client: EmbedClient):
        self.embed_client = embed_client
        self.collection = chroma_client.get_or_create_collection(
            name=settings.collection_name, 
            metadata={"hnsw:space": "cosine"}
        )
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            separators=["\n\n", "\n", ". ", " ", ""]
        )

    async def process_text_and_save(self, text: str, base_metadata: dict):
        """Разбивает текст на чанки, получает векторы и сохраняет в Chroma."""
        chunks = self.splitter.split_text(text)
        if not chunks:
            return 0

        for start in range(0, len(chunks), settings.batch_size):
            batch = chunks[start: start + settings.batch_size]
            embeddings = await self.embed_client.get_embeddings(batch)

            source_id = base_metadata.get("source", "unknown")
            # Детерминированный ID для апдейта (исключает дубли при повторной загрузке)
            ids =[hashlib.md5(f"{source_id}_{start+i}".encode()).hexdigest() for i in range(len(batch))]
            
            metadatas =[]
            for i in range(len(batch)):
                meta = base_metadata.copy()
                meta.update({
                    "chunk_index": start + i,
                    "total_chunks": len(chunks)
                })
                metadatas.append(meta)

            self.collection.upsert(ids=ids, embeddings=embeddings, documents=batch, metadatas=metadatas)
            
        return len(chunks)