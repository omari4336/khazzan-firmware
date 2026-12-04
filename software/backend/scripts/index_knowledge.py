"""(Re)build the chatbot knowledge base from docs/knowledge/*.md.

usage (from khazzan/backend): python scripts/index_knowledge.py
Uses EMBEDDING_PROVIDER from .env (fastembed downloads its model once, ~220 MB).
The chat also indexes automatically on the first knowledge search if the table is empty.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.chat.knowledge import get_embedder, index_knowledge, search  # noqa: E402
from app.db import SessionLocal  # noqa: E402

if __name__ == "__main__":
    db = SessionLocal()
    n = index_knowledge(db)
    print(f"indexed {n} chunks with {get_embedder().name}")
    for qtext in ("كيف أنظف الخزان؟", "how do I find a leak?"):
        top = search(db, qtext, k=1)[0]
        print(f"  {qtext!r} -> {top['title']} ({top['score']})")
