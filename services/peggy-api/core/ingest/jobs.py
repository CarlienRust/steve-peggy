"""Async ingest jobs — Inngest-compatible event shape; sync asyncio fallback."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

import config
from core.ingest.chunker import chunk_text, paper_to_chunks
from core.ingest.html_text import extract_text_from_html, is_html
from core.ingest.pdf import extract_text_from_pdf, is_pdf
from core.ingest.pubmed import fetch_by_pmid, resolve_doi, search_pubmed
from core.store import catalog, file_store, qdrant_store


@dataclass
class IngestPayload:
    pmids: list[str]
    dois: list[str]
    search_query: str | None
    source_type: str = "literature"
    user_id: str = "dev-user"


async def run_ingest_job(job_id: str, payload: dict) -> None:
    user_id = payload.get("user_id", "dev-user")
    await catalog.update_job(job_id, "running")
    ingested = []
    skipped = []
    errors = []
    try:
        pmids = list(payload.get("pmids") or [])
        for doi in payload.get("dois") or []:
            pmid = await resolve_doi(doi)
            if pmid:
                pmids.append(pmid)
            else:
                errors.append(f"Could not resolve DOI: {doi}")
        if payload.get("search_query"):
            pmids.extend(await search_pubmed(payload["search_query"], max_results=config.MAX_PMIDS_PER_INGEST))
        pmids = list(dict.fromkeys(pmids))[: config.MAX_PMIDS_PER_INGEST]
        source_type = payload.get("source_type", "literature")
        workspace_id = payload.get("workspace_id")
        for pmid in pmids:
            try:
                if await catalog.count_papers(user_id) >= config.MAX_PAPERS_PER_USER:
                    errors.append(f"Paper limit reached ({config.MAX_PAPERS_PER_USER}); stopping ingest.")
                    break
                paper = await fetch_by_pmid(pmid)
                if not paper:
                    errors.append(f"No record for PMID {pmid}")
                    continue
                record = await catalog.record_paper(
                    user_id,
                    paper.pmid,
                    paper.doi,
                    paper.title,
                    paper.authors,
                    paper.year,
                    source_type,
                    workspace_id=workspace_id,
                    journal=getattr(paper, "journal", "") or "",
                )
                from core.ingest.evidence_meta import persist_evidence_fields

                await persist_evidence_fields(
                    user_id,
                    record["paper_id"],
                    {
                        "publication_types": getattr(paper, "publication_types", None) or [],
                        "abstract": paper.abstract,
                        "url": getattr(paper, "url", "") or "",
                        "full_text": bool(paper.abstract),
                    },
                )
                if record["status"] == "duplicate":
                    skipped.append({"pmid": pmid, "title": paper.title, "paper_id": record["paper_id"]})
                    continue
                chunks = paper_to_chunks(paper, source_type=source_type)
                for chunk in chunks:
                    chunk.metadata["paper_id"] = record["paper_id"]
                n = qdrant_store.upsert_chunks(
                    chunks,
                    source_type=source_type,
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
                ingested.append({"pmid": pmid, "title": paper.title, "chunks": n})
            except Exception as e:
                errors.append(f"PMID {pmid}: {e}")
        await catalog.update_job(
            job_id, "completed", result={"ingested": ingested, "skipped": skipped, "errors": errors}
        )
    except Exception as e:
        await catalog.update_job(job_id, "failed", error=str(e))


def schedule_ingest(job_id: str, payload: dict) -> None:
    """Fire-and-forget background task (local dev / no Inngest)."""
    asyncio.create_task(run_ingest_job(job_id, payload))


class DuplicateDocumentError(Exception):
    def __init__(self, paper_id: int, title: str):
        self.paper_id = paper_id
        self.title = title
        super().__init__(f"Already ingested: {title}")


async def _persist_upload_bytes(
    *,
    user_id: str,
    workspace_id: str | None,
    paper_id: int,
    filename: str | None,
    content_type: str | None,
    raw: bytes,
    source_type: str = "literature",
) -> None:
    ws = (workspace_id or "").strip() or None
    storage_key = await file_store.put_bytes(
        user_id=user_id,
        workspace_id=ws,
        paper_id=int(paper_id),
        filename=filename or "upload",
        data=raw,
        content_type=content_type,
        source_type=source_type,
    )
    updated = await catalog.update_paper(
        user_id,
        paper_id,
        {
            "storage_key": storage_key,
            "original_filename": filename or "",
            "content_type": content_type or "",
            **({"full_text": True} if source_type not in ("sample_datasets",) else {}),
        },
    )
    if not updated:
        raise RuntimeError(f"Could not save storage_key on paper {paper_id}")


async def _upload_pdf_storage_only(
    raw: bytes,
    filename: str | None,
    content_type: str | None,
    title: str,
    source_type: str,
    user_id: str,
    workspace_id: str | None,
) -> dict:
    """Store PDF bytes only. No LLM. No Qdrant until search/RAG."""
    doc_id = filename or title
    proposed: dict = {}
    abstract = ""
    try:
        text, _pages = extract_text_from_pdf(raw)
        if text.strip():
            abstract = text[:12000]
            from core.ingest.doi_pdf import doi_from_first_page, lookup_openalex_doi

            doi = doi_from_first_page(text)
            if doi:
                proposed = await lookup_openalex_doi(doi)
                proposed["doi"] = doi
    except Exception:
        logger.debug("storage-only pdf text skim failed", exc_info=True)
    try:
        record = await catalog.record_paper(
            user_id,
            "",
            proposed.get("doi", "") or "",
            title,
            proposed.get("authors", "") or "",
            str(proposed.get("year", "") or ""),
            source_type,
            workspace_id=workspace_id,
        )
    except DuplicateDocumentError as e:
        paper_id = e.paper_id
        await _persist_upload_bytes(
            user_id=user_id,
            workspace_id=workspace_id,
            paper_id=paper_id,
            filename=filename,
            content_type=content_type,
            raw=raw,
            source_type=source_type,
        )
        return {"chunks": 0, "paper_id": paper_id, "status": "updated", "proposed": proposed}
    paper_id = record["paper_id"]
    await _persist_upload_bytes(
        user_id=user_id,
        workspace_id=workspace_id,
        paper_id=paper_id,
        filename=filename,
        content_type=content_type,
        raw=raw,
        source_type=source_type,
    )
    patch: dict = {"full_text": True}
    if abstract:
        patch["abstract"] = abstract
    if proposed.get("doi"):
        patch["doi"] = proposed["doi"]
    await catalog.update_paper(user_id, paper_id, patch)
    return {"chunks": 0, "paper_id": paper_id, "status": "created", "proposed": proposed}


async def ingest_upload_bytes(
    raw: bytes,
    filename: str | None,
    content_type: str | None,
    title: str,
    source_type: str = "literature",
    user_id: str = "dev-user",
    workspace_id: str | None = None,
) -> dict:
    """Ingest uploaded file bytes (PDF, HTML, or UTF-8 text/markdown)."""
    doc_id = filename or title
    if source_type in ("sample_datasets", "project_documents"):
        record = await catalog.record_paper(
            user_id, "", "", title, "", "", source_type, workspace_id=workspace_id
        )
        paper_id = record["paper_id"]
        await _persist_upload_bytes(
            user_id=user_id,
            workspace_id=workspace_id,
            paper_id=paper_id,
            filename=filename,
            content_type=content_type,
            raw=raw,
            source_type=source_type,
        )
        return {"chunks": 0, "paper_id": paper_id, "status": "created"}
    if is_pdf(filename, content_type) and source_type in ("literature", "ethics_documents"):
        return await _upload_pdf_storage_only(
            raw, filename, content_type, title, source_type, user_id, workspace_id
        )
    if is_pdf(filename, content_type):
        try:
            text, pages = extract_text_from_pdf(raw)
        except Exception as e:
            raise ValueError(f"PDF extraction failed: {e}") from e
        if not text.strip():
            raise ValueError("No extractable text in PDF (scanned pages may need OCR later)")
        from core.ingest.doi_pdf import doi_from_first_page, lookup_openalex_doi

        proposed = {}
        doi = doi_from_first_page(text)
        if doi:
            proposed = await lookup_openalex_doi(doi)
            proposed["doi"] = doi
        meta = {"doc_id": doc_id, "title": title, "filename": doc_id, "pages": pages, "proposed": proposed}
    elif is_html(filename, content_type):
        text = extract_text_from_html(raw)
        if not text.strip():
            raise ValueError("No visible text in HTML file")
        meta = {"doc_id": doc_id, "title": title, "filename": doc_id}
    else:
        text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            raise ValueError("Empty document")
        meta = {"doc_id": doc_id, "title": title, "filename": doc_id}
    if workspace_id:
        meta["workspace_id"] = workspace_id
    try:
        result = await ingest_text_document(
            text, meta, source_type=source_type, user_id=user_id, workspace_id=workspace_id
        )
    except DuplicateDocumentError as e:
        paper_id = e.paper_id
        await _persist_upload_bytes(
            user_id=user_id,
            workspace_id=workspace_id,
            paper_id=paper_id,
            filename=filename,
            content_type=content_type,
            raw=raw,
            source_type=source_type,
        )
        chunk_meta = {**meta, "paper_id": paper_id}
        chunks = chunk_text(text, chunk_meta)
        try:
            n = qdrant_store.upsert_chunks(
                chunks,
                source_type=source_type,
                user_id=user_id,
                workspace_id=workspace_id,
            )
        except Exception:
            logger.exception("Re-index after duplicate upload failed for paper %s", paper_id)
            n = 0
        return {"chunks": n, "paper_id": paper_id, "status": "updated"}
    await _persist_upload_bytes(
        user_id=user_id,
        workspace_id=workspace_id,
        paper_id=result["paper_id"],
        filename=filename,
        content_type=content_type,
        raw=raw,
        source_type=source_type,
    )
    result["proposed"] = meta.get("proposed") or {}
    return result


async def ingest_text_document(
    text: str,
    metadata: dict,
    source_type: str = "literature",
    user_id: str = "dev-user",
    workspace_id: str | None = None,
) -> dict:
    title = metadata.get("title", metadata.get("doc_id", "Uploaded document"))
    ws = workspace_id or metadata.get("workspace_id")
    try:
        record = await catalog.record_paper(
            user_id,
            metadata.get("pmid", ""),
            metadata.get("doi", ""),
            title,
            metadata.get("authors", ""),
            metadata.get("year", ""),
            source_type,
            workspace_id=ws,
        )
    except Exception:
        raise
    if record["status"] == "duplicate":
        raise DuplicateDocumentError(record["paper_id"], title)
    paper_id = record["paper_id"]
    chunks = chunk_text(text, {**metadata, "source_type": source_type, "paper_id": paper_id})
    try:
        n = qdrant_store.upsert_chunks(
            chunks,
            source_type=source_type,
            user_id=user_id,
            workspace_id=ws,
        )
    except Exception:
        raise
    return {"chunks": n, "paper_id": record["paper_id"], "status": "created"}


async def ingest_findings_json(
    data: dict, user_id: str = "dev-user", workspace_id: str | None = None
) -> dict:
    narrative = data.get("narrative") or json.dumps(data.get("findings", []))
    title = data.get("title", "My findings")
    meta = {
        "doc_id": title,
        "title": title,
        "cohort": data.get("cohort", ""),
        "source_type": "own_findings",
    }
    return await ingest_text_document(
        narrative, meta, source_type="own_findings", user_id=user_id, workspace_id=workspace_id
    )
