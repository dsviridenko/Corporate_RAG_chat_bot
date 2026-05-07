from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    
    chroma_host: str = "chroma"
    chroma_port: int = 8001
    collection_name: str = "qa_collection"

    
    embed_url: str = "http://embed-service:11434"
    llm_url: str = "http://llm-service:11434/v1/chat/completions"
    rerank_url: str = "http://rerank-service:8003/api/rerank"
    api_key: str = None
    
    fetch_multiplier: int = 3
    n_results: int = 10 
    
    embed_model_name: str = "frida"
    llm_model_name: str = "my_new_chat"
    
    
    request_timeout: float = 60.0

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
