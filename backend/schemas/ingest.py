from pydantic import BaseModel
from typing import List, Optional

class Link(BaseModel):
    doc_name: str
    url: str

class Page(BaseModel):
    source_url: str
    title: Optional[str] = None
    content: str
    links: List[Link] =[]

# Схема для батча
class BatchPageIngestRequest(BaseModel):
    pages: List[Page]