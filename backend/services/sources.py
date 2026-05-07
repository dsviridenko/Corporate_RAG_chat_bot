import os
from typing import List, Dict, Any, Optional
from urllib.parse import unquote, urlparse


def _resolve_title(meta: Dict[str, Any], source: Optional[str], link_url: Optional[str]) -> str:
    """Подбирает человекочитаемое имя источника из доступных полей метаданных."""
    title = meta.get("page_title") or meta.get("link_text")
    if title:
        return str(title).strip()
    candidate = link_url or source
    if not candidate:
        return ""
    try:
        path = urlparse(candidate).path or candidate
    except Exception:
        path = candidate
    name = os.path.basename(path.rstrip("/"))
    return unquote(name) if name else candidate


def build_sources(retrieved: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Из retrieved формирует уникальный список источников для ответа фронту."""
    if not retrieved:
        return []
    seen: set[tuple] = set()
    out: list[dict] = []
    for hit in retrieved:
        meta = hit.get("meta") or {}
        source = meta.get("source")
        link_url = meta.get("link_url")
        if not source and not link_url:
            continue
        key = (source, link_url)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "type": meta.get("type"),
            "title": _resolve_title(meta, source, link_url),
            "source": source,
            "link_url": link_url,
            "processed_at": meta.get("processed_at"),
        })
    return out
