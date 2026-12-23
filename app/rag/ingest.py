"""Reads an uploaded document into searchable passages.

ingest_document runs in the background after an upload: the upload answers at once and the
document's status ("processing", "ready", "failed") says how it went. The slow part (reading,
cutting, embedding) runs in a worker thread with no database connection held.

A new upload with the same file name (ignoring case) replaces the older one once it is ready; when a
newer one is already ready, an older one that finishes late gives way. A failed upload replaces
nothing. A per-name advisory lock, taken before any row lock, keeps simultaneous uploads of one name
from deadlocking or both staying.
"""
import asyncio
import logging

from sqlalchemy import func, select, text

from app.db import SessionLocal
from app.models import Chunk, Document
from app.rag.chunk import chunk_pages
from app.rag.embedder import get_embedder
from app.rag.extract import ExtractionError, extract_pages

log = logging.getLogger(__name__)

MAX_CHUNKS_PER_DOCUMENT = 3000
EMBED_BATCH = 64
GENERIC_FAILURE = "Something went wrong while reading this document. Please try uploading it again."

_slots = asyncio.Semaphore(2)  # at most two documents are being read at once


async def ingest_document(document_id: int) -> None:
    async with _slots:
        try:
            await _ingest(document_id)
        except Exception:
            log.exception("Reading document %s failed", document_id)
            await _fail(document_id, GENERIC_FAILURE)


async def ingest_unfinished() -> int:
    """Re-reads documents a restart interrupted. Returns how many it looked at."""
    async with SessionLocal() as session:
        ids = (
            await session.execute(
                select(Document.id)
                .where(Document.status == "processing")
                .order_by(Document.id)
            )
        ).scalars().all()
    for document_id in ids:
        await ingest_document(document_id)
    return len(ids)


def _file_key(document: Document) -> str:
    return document.file_name.lower()


async def _ingest(document_id: int) -> None:
    async with SessionLocal() as session:
        document = await session.get(Document, document_id)
        if document is None or document.status != "processing" or document.content is None:
            return
        file_format, data, key = document.file_format, document.content, _file_key(document)
    try:
        page_count, drafts, vectors, model = await asyncio.to_thread(_read, file_format, data)
    except ExtractionError as error:
        await _fail(document_id, str(error))
        return
    await _save(document_id, key, page_count, drafts, vectors, model)


def _read(file_format: str, data: bytes):
    pages = extract_pages(file_format, data)
    drafts = chunk_pages(pages)
    if not drafts:
        raise ExtractionError("This document has no usable text.")
    if len(drafts) > MAX_CHUNKS_PER_DOCUMENT:
        raise ExtractionError(f"This document is too long to search (more than {MAX_CHUNKS_PER_DOCUMENT} passages).")
    embedder = get_embedder()
    texts = [d.text for d in drafts]
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        vectors.extend(embedder.embed_documents(texts[start : start + EMBED_BATCH]))
    return len(pages), drafts, vectors, embedder.model_name


async def _save(document_id, key, page_count, drafts, vectors, model) -> None:
    async with SessionLocal() as session, session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})
        document = (
            await session.execute(select(Document).where(Document.id == document_id).with_for_update())
        ).scalar_one_or_none()
        if document is None or document.status != "processing":
            return  # deleted while it was being read
        session.add_all(
            Chunk(document_id=document.id, ordinal=d.ordinal, page=d.page, text=d.text, embedding=v, embedding_model=model)
            for d, v in zip(drafts, vectors, strict=True)
        )
        document.status, document.error = "ready", None
        document.chunk_count, document.page_count = len(drafts), page_count
        await session.flush()

        same_name = func.lower(Document.file_name) == document.file_name.lower()
        newer_is_ready = (
            await session.execute(
                select(Document.id).where(same_name, Document.id > document.id, Document.status == "ready").limit(1)
            )
        ).first()
        if newer_is_ready:
            await session.delete(document)  # its passages go with it (cascade)
            return
        for older in (await session.execute(select(Document).where(same_name, Document.id < document.id))).scalars():
            await session.delete(older)


async def _fail(document_id: int, message: str) -> None:
    async with SessionLocal() as session, session.begin():
        document = (
            await session.execute(select(Document).where(Document.id == document_id).with_for_update())
        ).scalar_one_or_none()
        if document is None or document.status != "processing":
            return
        document.status, document.error, document.content = "failed", message, None
