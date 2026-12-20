"""Index stored PDFs into Qdrant when search/RAG needs them (not on upload)."""

from __future__ import annotations

import logging

from core.ingest.chunker import chunk_text
from core.ingest.pdf import extract_text_from_pdf
from core.rag.document_seed import load_paper_text
from core.store import catalog, file_store, qdrant_store

logger = logging.getLogger(__name__)

_STORAGE_ONLY_TYPES = frozenset({"literature", "ethics_documents"})


async def ensure_workspace_corpus_indexed(
    user_id: str,
    workspace_id: str,
    source_types: list[str] | None = None,
) -> None:
    types = source_types or ["literature"]
    if not any(st in _STORAGE_ONLY_TYPES or st == "own_findings" for st in types):
        return
    for st in types:
        papers = await catalog.list_papers(user_id, workspace_id=workspace_id, source_type=st)
        for paper in papers:
            try:
                await ensure_paper_indexed(user_id, paper)
            except Exception:
                logger.debug("lazy index skipped paper %s", paper.get("id"), exc_info=True)


async def ensure_paper_indexed(user_id: str, paper: dict) -> int:
    """Chunk and upsert if the paper has a stored file. Returns chunk count (0 if skipped)."""
    paper_id = int(paper.get("id") or 0)
    if not paper_id or not paper.get("storage_key"):
        return 0
    st = paper.get("source_type") or "literature"
    workspace_id = paper.get("workspace_id")
    if qdrant_store.list_paper_chunks(paper_id=paper_id, source_type=st, user_id=user_id):
        return 0
    text = ""
    try:
        text = await load_paper_text(user_id, paper)
    except Exception:
        try:
            raw = await file_store.get_paper_bytes(user_id, paper)
            if raw:
                text, _pages = extract_text_from_pdf(raw)
        except Exception:
            logger.debug("lazy index no text for paper %s", paper_id, exc_info=True)
            return 0
    if not text.strip():
        return 0
    meta = {
        "doc_id": paper.get("original_filename") or paper.get("title") or str(paper_id),
        "title": paper.get("title") or "",
        "paper_id": paper_id,
        "source_type": st,
        "workspace_id": workspace_id,
    }
    chunks = chunk_text(text, meta)
    if not chunks:
        return 0
    return qdrant_store.upsert_chunks(
        chunks,
        source_type=st,
        user_id=user_id,
        workspace_id=workspace_id,
    )