"""Corpus loader (PDF/TXT), chunking, SQLite/Postgres persistence, and FAISS index builder."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Sequence

import numpy as np

if TYPE_CHECKING:
    import faiss
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
import yaml

from app.core.config import get_settings
from app.core.database import create_db_engine, create_session_factory
from app.models.scheme import Scheme, SchemeChunk
from app.schemes.embeddings import (
    CANARY_SENTENCES,
    EmbeddingBackend,
    get_embedding_backend,
)

SCHEMES_DIR = Path(__file__).resolve().parent
DEFAULT_CORPUS_DIR = SCHEMES_DIR / "corpus"
DEFAULT_INDEX_DIR = SCHEMES_DIR / "index_data"

HEADING_RE = re.compile(r"^(?:#{1,4}\s+.+|[A-Z0-9][A-Z0-9\s\-/()]{4,60}:?)$")


class CorpusDocMeta(BaseModel):
    """Manifest metadata for an official scheme document in corpus/."""

    filename: str = Field(min_length=1)
    scheme_code: str = Field(min_length=1)
    scheme_name: str | None = None
    scheme_level: str = "state"
    language: str = "en"
    doc_title: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    last_verified: datetime


class CorpusManifest(BaseModel):
    """Manifest schema (corpus/manifest.yaml)."""

    documents: list[CorpusDocMeta] = Field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ChunkRecord:
    """In-memory / serialized chunk metadata stored alongside the FAISS index."""

    chunk_id: str
    scheme_id: str
    scheme_code: str
    language: str
    page: int
    chunk_index: int
    doc_title: str
    source_url: str
    last_verified: str
    content: str


def split_text_by_headings(text: str, *, max_chars: int = 700) -> list[str]:
    """Split plain text or markdown into coherent chunks by headings or paragraphs."""
    lines = text.splitlines()
    sections: list[str] = []
    buffer: list[str] = []

    def _flush() -> None:
        joined = "\n".join(buffer).strip()
        if joined:
            sections.append(joined)
        buffer.clear()

    for line in lines:
        stripped = line.strip()
        if HEADING_RE.match(stripped) and buffer:
            _flush()
        buffer.append(line)
        if sum(len(x) + 1 for x in buffer) >= max_chars and not stripped:
            _flush()
    _flush()

    chunks: list[str] = []
    for sec in sections:
        if len(sec) <= max_chars:
            chunks.append(sec)
        else:
            paragraphs = [p.strip() for p in sec.split("\n\n") if p.strip()]
            current = ""
            for para in paragraphs:
                if current and len(current) + len(para) + 2 > max_chars:
                    chunks.append(current)
                    current = para
                else:
                    current = f"{current}\n\n{para}".strip() if current else para
            if current:
                chunks.append(current)
    return chunks


def extract_document_pages(file_path: Path) -> list[tuple[int, str]]:
    """Extract (page_number, text) pairs from a PDF or plain-text/markdown file."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(file_path))
        pages: list[tuple[int, str]] = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                pages.append((idx, txt))
        return pages

    raw = file_path.read_text(encoding="utf-8").strip()
    return [(1, raw)] if raw else []


def load_corpus_manifest(corpus_dir: Path) -> CorpusManifest:
    """Load corpus/manifest.yaml if present, else return an empty manifest."""
    manifest_path = corpus_dir / "manifest.yaml"
    if not manifest_path.exists():
        return CorpusManifest()
    with manifest_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return CorpusManifest.model_validate(data)


def _ensure_scheme_row(db: Session, doc: CorpusDocMeta) -> Scheme:
    """Return existing Scheme by code or create a minimal record linked to manifest metadata."""
    existing = db.execute(select(Scheme).where(Scheme.code == doc.scheme_code)).scalar_one_or_none()
    verified = (
        doc.last_verified.replace(tzinfo=timezone.utc)
        if doc.last_verified.tzinfo is None
        else doc.last_verified.astimezone(timezone.utc)
    )
    if existing is not None:
        return existing

    scheme = Scheme(
        code=doc.scheme_code,
        name=doc.scheme_name or doc.scheme_code.upper(),
        level=doc.scheme_level,
        summary=f"Corpus entry for {doc.doc_title}",
        documents_required_json=[],
        source_url=doc.source_url,
        last_verified=verified,
    )
    db.add(scheme)
    db.flush()
    return scheme


def build_scheme_index(
    db: Session,
    *,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    index_dir: Path = DEFAULT_INDEX_DIR,
    embedding_backend: EmbeddingBackend,
) -> int:
    """Ingest corpus PDFs/texts into scheme_chunks and persist a FAISS index to disk."""
    manifest = load_corpus_manifest(corpus_dir)
    index_dir.mkdir(parents=True, exist_ok=True)

    chunk_records: list[ChunkRecord] = []
    texts_to_embed: list[str] = []

    for doc in manifest.documents:
        file_path = corpus_dir / doc.filename
        if not file_path.exists():
            raise FileNotFoundError(f"Corpus document listed in manifest not found: {file_path}")

        scheme = _ensure_scheme_row(db, doc)
        db.execute(
            delete(SchemeChunk).where(
                SchemeChunk.scheme_id == scheme.id,
                SchemeChunk.doc_title == doc.doc_title,
            )
        )
        verified = (
            doc.last_verified.replace(tzinfo=timezone.utc)
            if doc.last_verified.tzinfo is None
            else doc.last_verified.astimezone(timezone.utc)
        )

        chunk_idx = 0
        for page_num, page_text in extract_document_pages(file_path):
            for piece in split_text_by_headings(page_text):
                faiss_idx = len(chunk_records)
                meta_header = f"[scheme={doc.scheme_code} lang={doc.language} page={page_num}]"
                stored_content = f"{meta_header}\n{piece}"
                row = SchemeChunk(
                    scheme_id=scheme.id,
                    chunk_index=chunk_idx,
                    doc_title=doc.doc_title,
                    source_url=doc.source_url,
                    content=stored_content,
                    embedding_id=str(faiss_idx),
                    last_verified=verified,
                )
                db.add(row)
                db.flush()

                chunk_records.append(
                    ChunkRecord(
                        chunk_id=row.id,
                        scheme_id=scheme.id,
                        scheme_code=doc.scheme_code,
                        language=doc.language,
                        page=page_num,
                        chunk_index=chunk_idx,
                        doc_title=doc.doc_title,
                        source_url=doc.source_url,
                        last_verified=verified.isoformat(),
                        content=piece,
                    )
                )
                texts_to_embed.append(piece)
                chunk_idx += 1

    db.commit()

    import faiss

    index = faiss.IndexFlatIP(embedding_backend.dimension)
    if texts_to_embed:
        vectors = embedding_backend.encode(texts_to_embed)
        index.add(np.ascontiguousarray(vectors, dtype=np.float32))

    faiss.write_index(index, str(index_dir / "schemes.faiss"))
    meta_payload = [
        {
            "chunk_id": rec.chunk_id,
            "scheme_id": rec.scheme_id,
            "scheme_code": rec.scheme_code,
            "language": rec.language,
            "page": rec.page,
            "chunk_index": rec.chunk_index,
            "doc_title": rec.doc_title,
            "source_url": rec.source_url,
            "last_verified": rec.last_verified,
            "content": rec.content,
        }
        for rec in chunk_records
    ]
    (index_dir / "chunks_meta.json").write_text(
        json.dumps(meta_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    canary_vecs = embedding_backend.encode(list(CANARY_SENTENCES))
    index_meta = {
        "embedding_backend": getattr(
            embedding_backend, "backend_id", embedding_backend.__class__.__name__
        ),
        "model_name": getattr(embedding_backend, "model_name", ""),
        "model_sha256": getattr(embedding_backend, "model_sha256", ""),
        "dimension": int(embedding_backend.dimension),
        "canary_sentences": list(CANARY_SENTENCES),
        "canary_vectors": canary_vecs.tolist(),
    }
    (index_dir / "index_meta.json").write_text(
        json.dumps(index_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return len(chunk_records)


def verify_index_compatibility(
    index_dir: Path, embedding_backend: EmbeddingBackend
) -> tuple[bool, str]:
    """Verify index_meta.json matches the active embedding backend and canary vectors."""
    meta_path = index_dir / "index_meta.json"
    if not meta_path.exists():
        return False, f"index_meta.json missing in {index_dir}; run 'make index' to rebuild."

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"Invalid index_meta.json: {exc}"

    active_id = getattr(embedding_backend, "backend_id", embedding_backend.__class__.__name__)
    stored_id = str(meta.get("embedding_backend", ""))
    if stored_id != active_id:
        return (
            False,
            f"Embedding backend mismatch: index built with {stored_id!r}, active is {active_id!r}.",
        )

    stored_dim = int(meta.get("dimension", -1))
    if stored_dim != int(embedding_backend.dimension):
        return (
            False,
            f"Embedding dimension mismatch: index has {stored_dim}, active has {embedding_backend.dimension}.",
        )

    sentences = meta.get("canary_sentences") or []
    stored_vecs = meta.get("canary_vectors") or []
    if not sentences or len(sentences) != len(stored_vecs):
        return False, "index_meta.json canary vectors missing or malformed."

    current_vecs = embedding_backend.encode([str(s) for s in sentences])
    stored_arr = np.asarray(stored_vecs, dtype=np.float32)
    if current_vecs.shape != stored_arr.shape:
        return False, f"Canary shape mismatch: {current_vecs.shape} != {stored_arr.shape}"

    sims = np.sum(current_vecs * stored_arr, axis=1)
    min_sim = float(np.min(sims))
    if min_sim < 0.999:
        return (
            False,
            f"Canary vector mismatch (min cosine similarity {min_sim:.4f} < 0.999); run 'make index'.",
        )
    return True, "ok"


def load_saved_index(index_dir: Path = DEFAULT_INDEX_DIR) -> tuple["faiss.Index", list[ChunkRecord]]:
    """Load persisted FAISS index and chunk metadata from disk."""
    import faiss

    faiss_path = index_dir / "schemes.faiss"
    meta_path = index_dir / "chunks_meta.json"
    if not faiss_path.exists() or not meta_path.exists():
        raise FileNotFoundError(f"Scheme index not found in {index_dir}; run 'make index' first.")

    index = faiss.read_index(str(faiss_path))
    raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    records = [ChunkRecord(**item) for item in raw_meta]
    return index, records


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `make index`."""
    parser = argparse.ArgumentParser(description="Rebuild ArogyaPath scheme chunk & FAISS index")
    parser.add_argument("--corpus-dir", default=str(DEFAULT_CORPUS_DIR))
    parser.add_argument("--index-dir", default=str(DEFAULT_INDEX_DIR))
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    api_keys = [
        k
        for k in (
            settings.gemini_api_key,
            settings.gemini_api_key_2,
            settings.gemini_api_key_3,
            settings.gemini_api_key_4,
            settings.gemini_api_key_5,
        )
        if k and "replace-with" not in k
    ]
    backend = get_embedding_backend(settings.embedding_backend, api_keys=api_keys)
    try:
        with session_factory() as db:
            count = build_scheme_index(
                db,
                corpus_dir=Path(args.corpus_dir),
                index_dir=Path(args.index_dir),
                embedding_backend=backend,
            )
            print(f"Indexed {count} scheme chunks into {args.index_dir}")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
