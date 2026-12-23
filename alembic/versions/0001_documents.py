"""documents and their searchable passages

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TSVECTOR

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "documents",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("file_format", sa.Text(), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary()),
        sa.Column("status", sa.Text(), nullable=False, server_default="processing"),
        sa.Column("error", sa.Text()),
        sa.Column("page_count", sa.Integer()),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("file_format IN ('pdf', 'docx', 'md', 'txt')", name="documents_format_valid"),
        sa.CheckConstraint("status IN ('processing', 'ready', 'failed')", name="documents_status_valid"),
        sa.CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="documents_title_length"),
        sa.CheckConstraint("char_length(file_name) BETWEEN 1 AND 255", name="documents_file_name_length"),
        sa.CheckConstraint("file_size BETWEEN 0 AND 10485760", name="documents_size_valid"),
    )
    op.create_table(
        "chunks",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("document_id", sa.BigInteger(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer()),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.Column("tsv", TSVECTOR(), sa.Computed("to_tsvector('english', text)", persisted=True)),
        sa.UniqueConstraint("document_id", "ordinal", name="chunks_position_key"),
        sa.CheckConstraint("char_length(text) BETWEEN 1 AND 4000", name="chunks_text_length"),
    )
    op.create_index("chunks_tsv_idx", "chunks", ["tsv"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_table("chunks")
    op.drop_table("documents")
