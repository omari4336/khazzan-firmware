"""knowledge base chunks for the chatbot (pgvector if the server has it)

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-11
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

DIM = 384   # paraphrase-multilingual-MiniLM-L12-v2 (and the other providers are asked for 384 too)


def upgrade() -> None:
    conn = op.get_bind()
    has_vector = conn.execute(sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")).scalar()
    if has_vector:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        emb = f"vector({DIM})"
    else:
        # PostgreSQL without pgvector (e.g. a plain local install): store a float array and
        # rank in Python. docker-compose uses the pgvector image.
        emb = "double precision[]"
    op.execute(f"""
        CREATE TABLE knowledge_chunks (
            id SERIAL PRIMARY KEY,
            source VARCHAR(200) NOT NULL,
            title VARCHAR(300) NOT NULL,
            chunk_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            embedding_model VARCHAR(200) NOT NULL,
            embedding {emb} NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (source, chunk_index)
        )""")
    if has_vector:
        op.execute("CREATE INDEX ix_knowledge_chunks_embedding ON knowledge_chunks "
                   "USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.execute("DROP TABLE knowledge_chunks")
