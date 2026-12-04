"""Knowledge base for the chatbot: docs/knowledge/*.md -> chunks -> embeddings in PostgreSQL.

Embedding providers (EMBEDDING_PROVIDER):
  fastembed  local multilingual model (default model: paraphrase-multilingual-MiniLM-L12-v2, 384 dims)
  openai     OpenAI embeddings API (text-embedding-3-small, asked for 384 dims)
  hashing    character n-gram hashing, offline and deterministic (tests; weaker retrieval)
Vectors live in knowledge_chunks.embedding: pgvector `vector(384)` when the extension exists (cosine
search in SQL), otherwise a float array ranked in Python.
"""
from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import get_settings

log = logging.getLogger("khazzan.knowledge")
DIM = 384
MAX_CHUNK_CHARS = 1200


# ----------------------------------------------------------------------------- embeddings

class Embedder:
    name = "base"

    def embed(self, texts: list[str]) -> np.ndarray:  # (n, DIM), L2-normalised
        raise NotImplementedError


def _norm(a: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(a, axis=1, keepdims=True)
    return a / np.where(n == 0, 1, n)


class FastEmbedEmbedder(Embedder):
    def __init__(self, model: str):
        from fastembed import TextEmbedding
        self.name = f"fastembed:{model}"
        self.model = TextEmbedding(model)

    def embed(self, texts):
        return _norm(np.array(list(self.model.embed(texts)), dtype=float))


class OpenAIEmbedder(Embedder):
    def __init__(self, model: str, api_key: str):
        import openai
        self.model = model if model.startswith("text-embedding") else "text-embedding-3-small"
        self.name = f"openai:{self.model}"
        self.client = openai.OpenAI(api_key=api_key or None)

    def embed(self, texts):
        r = self.client.embeddings.create(model=self.model, input=texts, dimensions=DIM)
        return _norm(np.array([d.embedding for d in r.data], dtype=float))


def normalize_arabic(s: str) -> str:
    """Light Arabic normalisation: no diacritics / tatweel, unify alef, ya and ta marbuta."""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"[ً-ْٰـ]", "", s)
    s = re.sub("[إأآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    return s.lower()


class HashingEmbedder(Embedder):
    """Character 3-5-grams hashed into 384 buckets. No model download; good enough for tests."""
    name = "hashing:char3-5"

    def embed(self, texts):
        out = np.zeros((len(texts), DIM))
        for i, t in enumerate(texts):
            t = f" {normalize_arabic(t)} "
            for n in (3, 4, 5):
                for k in range(len(t) - n + 1):
                    h = int.from_bytes(hashlib.blake2b(t[k:k + n].encode(), digest_size=4).digest(), "little")
                    out[i, h % DIM] += 1.0 if h & 0x80000000 else -1.0
        return _norm(out)


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    s = get_settings()
    p = s.embedding_provider.lower()
    if p == "fastembed":
        return FastEmbedEmbedder(s.embedding_model)
    if p == "openai":
        return OpenAIEmbedder(s.embedding_model, s.embedding_api_key or s.llm_api_key)
    if p == "hashing":
        return HashingEmbedder()
    raise ValueError(f"unknown EMBEDDING_PROVIDER {s.embedding_provider!r}")


# ----------------------------------------------------------------------------- chunking

def chunk_markdown(md: str, source: str) -> list[dict]:
    """Split on ## headings; long sections are split on blank lines. Each chunk keeps the doc title."""
    lines = md.splitlines()
    doc_title = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("# ")), source)
    sections, cur_title, cur = [], doc_title, []
    for ln in lines:
        if ln.startswith("## "):
            if "".join(cur).strip():
                sections.append((cur_title, "\n".join(cur).strip()))
            cur_title, cur = ln[3:].strip(), []
        elif not ln.startswith("# "):
            cur.append(ln)
    if "".join(cur).strip():
        sections.append((cur_title, "\n".join(cur).strip()))
    chunks = []
    for title, body in sections:
        parts, buf = [], ""
        for para in re.split(r"\n\s*\n", body):
            if buf and len(buf) + len(para) > MAX_CHUNK_CHARS:
                parts.append(buf)
                buf = ""
            buf = f"{buf}\n\n{para}".strip()
        if buf:
            parts.append(buf)
        for p in parts:
            full_title = doc_title if title == doc_title else f"{doc_title} — {title}"
            chunks.append({"source": source, "title": full_title, "content": p})
    for i, c in enumerate(chunks):
        c["chunk_index"] = i
    return chunks


# ----------------------------------------------------------------------------- storage

def uses_pgvector(db: Session) -> bool:
    t = db.execute(text("SELECT udt_name FROM information_schema.columns "
                        "WHERE table_name = 'knowledge_chunks' AND column_name = 'embedding'")).scalar()
    return t == "vector"


def _vec_literal(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def index_knowledge(db: Session, folder: Path | None = None) -> int:
    """(Re)build the knowledge base from the markdown files. Returns the number of chunks."""
    folder = Path(folder or get_settings().knowledge_dir)
    chunks = []
    for f in sorted(folder.glob("*.md")):
        chunks += chunk_markdown(f.read_text(encoding="utf-8"), f.name)
    emb = get_embedder()
    vecs = emb.embed([f"{c['title']}\n{c['content']}" for c in chunks]) if chunks else np.zeros((0, DIM))
    pgv = uses_pgvector(db)
    db.execute(text("DELETE FROM knowledge_chunks"))
    for c, v in zip(chunks, vecs):
        val = _vec_literal(v) if pgv else [float(x) for x in v]
        db.execute(text(f"INSERT INTO knowledge_chunks (source, title, chunk_index, content, embedding_model, embedding) "
                        f"VALUES (:s, :t, :i, :c, :m, {'CAST(:e AS vector)' if pgv else ':e'})"),
                   {"s": c["source"], "t": c["title"], "i": c["chunk_index"], "c": c["content"], "m": emb.name,
                    "e": val})
    db.commit()
    log.info("knowledge base: %d chunks from %s (%s, %s)", len(chunks), folder, emb.name,
             "pgvector" if pgv else "float array")
    return len(chunks)


def search(db: Session, query: str, k: int = 3) -> list[dict]:
    """Top-k chunks by cosine similarity. Indexes the docs first if the table is empty or was
    built with another embedding model."""
    emb = get_embedder()
    stored = db.execute(text("SELECT embedding_model FROM knowledge_chunks LIMIT 1")).scalar()
    if stored != emb.name:
        index_knowledge(db)
    q = emb.embed([query])[0]
    if uses_pgvector(db):
        rows = db.execute(text("SELECT source, title, content, 1 - (embedding <=> CAST(:q AS vector)) AS score "
                               "FROM knowledge_chunks ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k"),
                          {"q": _vec_literal(q), "k": k}).all()
        return [{"source": r.source, "title": r.title, "text": r.content, "score": round(float(r.score), 3)}
                for r in rows]
    rows = db.execute(text("SELECT source, title, content, embedding FROM knowledge_chunks")).all()
    if not rows:
        return []
    m = np.array([r.embedding for r in rows], dtype=float)
    scores = m @ q
    order = np.argsort(-scores)[:k]
    return [{"source": rows[i].source, "title": rows[i].title, "text": rows[i].content,
             "score": round(float(scores[i]), 3)} for i in order]
