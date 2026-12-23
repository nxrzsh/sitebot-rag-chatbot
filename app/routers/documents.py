"""The admin's files: upload several at once, list, look at one, delete.

An upload is answered at once (202) and read in the background; each document's status says how it
went. Uploading a file with the same name as an existing one replaces it. Admin authentication is
done by middleware for everything under /api/admin.
"""
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import MAX_DOCUMENT_BYTES, Document
from app.rag.extract import ExtractionError, detect_format
from app.rag.ingest import ingest_document
from app.uploads import clean_file_name

router = APIRouter(prefix="/api/admin/documents", tags=["documents"])

MAX_FILES_PER_REQUEST = 50
TOO_LARGE = f"The file is larger than {MAX_DOCUMENT_BYTES // (1024 * 1024)} MB."


class UploadResult(BaseModel):
    file_name: str
    id: int | None = None
    error: str | None = None


class UploadOut(BaseModel):
    results: list[UploadResult]


class DocumentOut(BaseModel):
    id: int
    title: str
    file_name: str
    file_format: str
    file_size: int
    status: str
    error: str | None
    page_count: int | None
    chunk_count: int
    created_at: datetime


class DocumentPage(BaseModel):
    total: int
    items: list[DocumentOut]


def _out(document: Document) -> DocumentOut:
    return DocumentOut.model_validate(document, from_attributes=True)


@router.post("", response_model=UploadOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_documents(
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    session: AsyncSession = Depends(get_session),
) -> UploadOut:
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Send at most {MAX_FILES_PER_REQUEST} files at a time."
        )
    results = []
    for file in files:
        file_name = clean_file_name(file.filename)
        data = await file.read(MAX_DOCUMENT_BYTES + 1)
        if len(data) > MAX_DOCUMENT_BYTES:
            results.append(UploadResult(file_name=file_name, error=TOO_LARGE))
            continue
        try:
            file_format = detect_format(file_name, data)
        except ExtractionError as error:
            results.append(UploadResult(file_name=file_name, error=str(error)))
            continue
        stem = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
        document = Document(
            title=" ".join(stem.split()) or file_name,
            file_name=file_name,
            file_format=file_format,
            file_size=len(data),
            content=data,
        )
        session.add(document)
        await session.commit()
        background.add_task(ingest_document, document.id)
        results.append(UploadResult(file_name=file_name, id=document.id))
    return UploadOut(results=results)


async def _find(session: AsyncSession, document_id: int) -> Document:
    document = await session.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such document")
    return document


@router.get("", response_model=DocumentPage)
async def list_documents(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> DocumentPage:
    total = (await session.execute(select(func.count()).select_from(Document))).scalar_one()
    rows = (await session.execute(select(Document).order_by(Document.id.desc()).limit(limit).offset(offset))).scalars()
    return DocumentPage(total=total, items=[_out(d) for d in rows])


@router.get("/{document_id}", response_model=DocumentOut)
async def document_status(document_id: int, session: AsyncSession = Depends(get_session)) -> DocumentOut:
    return _out(await _find(session, document_id))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: int, session: AsyncSession = Depends(get_session)) -> Response:
    await session.delete(await _find(session, document_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
