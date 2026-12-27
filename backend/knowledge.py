import hashlib
import io
import json
import logging
import os
import re
from collections import Counter
from pathlib import Path
from threading import RLock
from time import perf_counter
from uuid import uuid4

from sqlalchemy import select

from .commerce import BusinessError, require, terms
from .db import DATA_DIR
from .models import Document, DocumentChunk

log = logging.getLogger(__name__)
MAX_BYTES = 10 * 1024 * 1024


class Knowledge:
    def __init__(self, directory=DATA_DIR):
        self.directory = directory
        self.lock = RLock()
        self.model_name = os.getenv("RAG_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        self.mode = os.getenv("RAG_MODE", "auto").lower()
        self.threshold = float(os.getenv("RAG_MIN_SCORE", ".30"))
        self.chunk_tokens = int(os.getenv("RAG_CHUNK_TOKENS", "500"))
        self.overlap = int(os.getenv("RAG_OVERLAP", "80"))
        if not 0 <= self.threshold <= 1 or not 0 <= self.overlap < self.chunk_tokens <= 2000:
            raise ValueError("Invalid RAG threshold, chunk size or overlap")
        if self.mode not in {"auto", "semantic", "lexical"}:
            raise ValueError("RAG_MODE must be auto, semantic, or lexical")
        self._model = None
        self._faiss = None
        self._backend_error = None

    def semantic_model(self):
        if self.mode == "lexical":
            return None
        if self._model is not None:
            return self._model
        if self._backend_error is None:
            try:
                import faiss
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(
                    self.model_name, device="cpu",
                    local_files_only=os.getenv("RAG_ALLOW_DOWNLOAD", "false").lower() != "true",
                )
                self._faiss = faiss
            except (ImportError, OSError, RuntimeError, ValueError) as exc:
                self._backend_error = f"{type(exc).__name__}: semantic model or FAISS unavailable"
                log.warning("Semantic retrieval is unavailable: %s", exc)
        if self._model is None and self.mode == "semantic":
            raise BusinessError(self._backend_error, 503)
        return self._model

    def extract(self, name, content):
        suffix = Path(name).suffix.lower()
        if suffix not in {".txt", ".md", ".pdf"}:
            raise BusinessError("Upload a PDF, TXT or Markdown file", 415)
        if not content or len(content) > MAX_BYTES:
            raise BusinessError("File must be between 1 byte and 10 MB", 413)
        try:
            if suffix != ".pdf":
                return [(None, content.decode("utf-8-sig"))]
            try:
                from pypdf import PdfReader
            except ImportError:
                import pymupdf

                with pymupdf.open(stream=content, filetype="pdf") as pdf:
                    return [(i, page.get_text()) for i, page in enumerate(pdf, 1) if i <= 200]
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted or len(reader.pages) > 200:
                raise BusinessError("Use an unlocked PDF with at most 200 pages")
            return [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, 1)]
        except BusinessError:
            raise
        except Exception as exc:
            raise BusinessError("Could not extract text from the uploaded document", 422) from exc

    def split(self, pages):
        with self.lock:
            model = self.semantic_model()
            tokenizer = model.tokenizer if model is not None else None
            for page, text in pages:
                if tokenizer is not None:
                    offsets = tokenizer(text, add_special_tokens=False, truncation=False, return_offsets_mapping=True)["offset_mapping"]
                else:
                    offsets = [match.span() for match in re.finditer(r"\S+", text)]
                for start in range(0, len(offsets), self.chunk_tokens - self.overlap):
                    stop = min(len(offsets), start + self.chunk_tokens)
                    yield page, text[offsets[start][0]:offsets[stop - 1][1]].strip()
                    if stop == len(offsets):
                        break

    def upload(self, db, name, content):
        name = Path(name.replace("\\", "/")).name[:180]
        pages = self.extract(name, content)
        if sum(len(text) for _, text in pages) > 1_000_000:
            raise BusinessError("Extracted document is too large", 413)
        digest = hashlib.sha256(content).hexdigest()
        if db.scalar(select(Document.id).where(Document.digest == digest)):
            raise BusinessError("This document has already been uploaded", 409)
        chunks = list(self.split(pages))
        if not chunks:
            raise BusinessError("No extractable text found. Use a text PDF or provide a TXT file.", 422)
        directory = self.directory / "documents"
        directory.mkdir(parents=True, exist_ok=True)
        document = Document(name=name, storage_name=uuid4().hex + Path(name).suffix.lower(), digest=digest)
        db.add(document)
        db.flush()
        db.add_all(DocumentChunk(document_id=document.id, page=page, text=text) for page, text in chunks)
        path = directory / document.storage_name
        try:
            path.write_bytes(content)
            db.commit()
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {"id": document.id, "name": document.name, "chunks": len(chunks)}

    def delete(self, db, document_id):
        doc = require(db, Document, document_id)
        storage_name = doc.storage_name
        db.delete(doc)
        db.commit()
        if storage_name:
            (self.directory / "documents" / storage_name).unlink(missing_ok=True)

    def records(self, db):
        return list(db.execute(select(DocumentChunk, Document.name).join(Document).order_by(DocumentChunk.id)))

    def embeddings(self, texts):
        import numpy as np

        windows = []
        boundaries = [0]
        model = self._model
        limit = model.max_seq_length - 4
        for text in texts:
            offsets = model.tokenizer(text, add_special_tokens=False, truncation=False, return_offsets_mapping=True)["offset_mapping"]
            for start in range(0, len(offsets), limit):
                end = min(start + limit, len(offsets))
                windows.append(text[offsets[start][0]:offsets[end - 1][1]])
            if boundaries[-1] == len(windows):
                windows.append(text)
            boundaries.append(len(windows))
        vectors = model.encode(windows, normalize_embeddings=True, show_progress_bar=False)
        combined = np.stack([vectors[a:b].mean(axis=0) for a, b in zip(boundaries, boundaries[1:])]).astype("float32")
        self._faiss.normalize_L2(combined)
        return combined

    def index(self, records, force=False):
        signature = hashlib.sha256()
        signature.update(self.model_name.encode())
        for chunk, _ in records:
            signature.update(json.dumps([chunk.id, chunk.text]).encode())
        digest = signature.hexdigest()
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / "knowledge.faiss"
        marker = self.directory / "knowledge.sha256"
        if not force and path.exists() and marker.exists() and marker.read_text() == digest:
            try:
                existing = self._faiss.read_index(str(path))
                if existing.ntotal == len(records):
                    return existing
            except RuntimeError:
                log.warning("Rebuilding unreadable FAISS index")
        vectors = self.embeddings([chunk.text for chunk, _ in records])
        index = self._faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        temporary = self.directory / "knowledge.tmp"
        self._faiss.write_index(index, str(temporary))
        temporary.replace(path)
        marker.write_text(digest)
        return index

    def reindex(self, db):
        with self.lock:
            records = self.records(db)
            model = self.semantic_model()
            if model is not None and records:
                self.index(records, force=True)
            return {"chunks": len(records), "mode": "semantic" if model is not None else "lexical"}

    @staticmethod
    def chunk_data(chunk, name):
        return {"chunk_id": chunk.id, "document_id": chunk.document_id, "source": name, "page": chunk.page, "text": chunk.text}

    def chunk(self, db, chunk_id):
        record = require(db, DocumentChunk, chunk_id)
        return self.chunk_data(record, require(db, Document, record.document_id).name)

    def search(self, db, query, top_k):
        start = perf_counter()
        with self.lock:
            records = self.records(db)
            model = self.semantic_model() if records else None
            mode = "semantic" if model is not None else "lexical"
            if model is not None:
                index = self.index(records)
                scores, positions = index.search(self.embeddings([query]), min(top_k, len(records)))
                ranked = [(float(score), int(position)) for score, position in zip(scores[0], positions[0])]
                threshold = self.threshold
            else:
                stop_words = {"what", "about", "doe", "your", "have", "tell", "policy", "is", "are",
                              "can", "any", "you", "me", "my", "of", "it", "in", "on", "to", "a", "an"}
                query_terms = set(terms(query)) - stop_words
                if not query_terms:
                    query_terms = set(terms(query))
                corpus = [set(terms(text.text + " " + name)) for text, name in records]
                frequencies = Counter(word for document in corpus for word in document)
                total_weight = sum(1 / max(frequencies[word], 1) for word in query_terms) or 1
                ranked = []
                for i, document in enumerate(corpus):
                    title_words = set(terms(records[i][1]))
                    coverage = sum(1 / frequencies[word] for word in query_terms & document) / total_weight
                    title_coverage = sum(1 / frequencies[word] for word in query_terms & title_words) / total_weight
                    ranked.append((min(1, coverage * .8 + title_coverage * .2), i))
                ranked = sorted(ranked, reverse=True)[:top_k]
                threshold = min(self.threshold, .20)
            chunks = [
                self.chunk_data(*records[position]) | {"score": round(score, 4)}
                for score, position in ranked if position >= 0 and score > 0 and score >= threshold
            ]
            return {
                "query": query, "chunks": chunks, "match_count": len(chunks),
                "mode": mode if records else "empty", "threshold": threshold,
                "latency_ms": round((perf_counter() - start) * 1000, 2), "provider_note": self._backend_error,
                "context": "\n\n".join(f"[{chunk['chunk_id']}] {chunk['source']}\n{chunk['text']}" for chunk in chunks),
            }


knowledge = Knowledge()
