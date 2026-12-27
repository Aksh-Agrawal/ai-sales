from collections import defaultdict

from fastapi import APIRouter, File, UploadFile
from sqlalchemy import func, select

from ..db import row
from ..knowledge import MAX_BYTES, knowledge
from ..models import Document, DocumentChunk
from ..schemas import SearchInput
from . import DB

router = APIRouter(prefix="/api", tags=["Policy documents"])


@router.get("/documents")
def documents(db: DB):
    counts = defaultdict(int, db.execute(select(DocumentChunk.document_id, func.count()).group_by(DocumentChunk.document_id)).all())
    return [row(doc) | {"chunks": counts[doc.id]} for doc in db.scalars(select(Document).order_by(Document.id))]


@router.post("/documents", status_code=201)
def upload_document(db: DB, file: UploadFile = File()):
    return knowledge.upload(db, file.filename or "", file.file.read(MAX_BYTES + 1))


@router.delete("/documents/{document_id}")
def delete_document(document_id: int, db: DB):
    knowledge.delete(db, document_id)
    return {"deleted": True}


@router.post("/knowledge/search")
def rag_search(payload: SearchInput, db: DB):
    return knowledge.search(db, payload.query, payload.top_k)


@router.post("/knowledge/reindex")
def rebuild_index(db: DB):
    return knowledge.reindex(db)
