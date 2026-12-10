"""Add pgvector embeddings to resource chunks.

Revision ID: 071f15d6a002
Revises: b7fd6014e66e
Create Date: 2026-12-09

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision: str = "071f15d6a002"
down_revision: Union[str, Sequence[str], None] = "b7fd6014e66e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        embedding_type = Vector(768)
    else:
        embedding_type = sa.JSON()

    with op.batch_alter_table("resource_chunks") as batch_op:
        batch_op.drop_column("embedding_placeholder")
        batch_op.add_column(
            sa.Column("chunk_index", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("embedding", embedding_type, nullable=True))
        batch_op.add_column(sa.Column("metadata", sa.JSON(), nullable=True))

    op.create_index(
        "ix_resource_chunks_embedding_hnsw",
        "resource_chunks",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_resource_chunks_embedding_hnsw", table_name="resource_chunks")
    with op.batch_alter_table("resource_chunks") as batch_op:
        batch_op.drop_column("metadata")
        batch_op.drop_column("embedding")
        batch_op.drop_column("chunk_index")
        batch_op.add_column(
            sa.Column("embedding_placeholder", sa.JSON(), nullable=True)
        )
