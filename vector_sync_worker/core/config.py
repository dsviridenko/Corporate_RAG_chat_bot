from pathlib import Path
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    postgres_dsn: str
    
    chroma_host: str = "chroma"
    chroma_port: int = 8001
    collection_name: str = "qa_collection"     # Для обычных документов
    
    ocr_service_url: str = "http://ocr-service:8080"
    embed_service_url: str = "http://embed-service:11434"
    embed_model_name: str = "frida"
    
    base_site_url: str = "https://portal.com"
    upload_dir: Path = Path("/app/uploads")
    
    batch_size: int = 64
    chunk_size: int = 1000
    chunk_overlap: int = 200

settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
(settings.upload_dir / "processed").mkdir(parents=True, exist_ok=True)
(settings.upload_dir / "error").mkdir(parents=True, exist_ok=True)