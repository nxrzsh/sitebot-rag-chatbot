from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 384
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024


class Base(DeclarativeBase):
    pass


class Document(Base):
    """A file the admin uploaded. Visitors' answers may only come from the ready ones."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("file_format IN ('pdf', 'docx', 'md', 'txt')", name="documents_format_valid"),
        CheckConstraint("status IN ('processing', 'ready', 'failed')", name="documents_status_valid"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="documents_title_length"),
        CheckConstraint("char_length(file_name) BETWEEN 1 AND 255", name="documents_file_name_length"),
        CheckConstraint(f"file_size BETWEEN 0 AND {MAX_DOCUMENT_BYTES}", name="documents_size_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    file_name: Mapped[str] = mapped_column(Text)
    file_format: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(Integer)
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(Text, default="processing", server_default="processing")
    error: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Chunk(Base):
    """One searchable passage of a document, with its vector and a text-search column."""

    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "ordinal", name="chunks_position_key"),
        CheckConstraint("char_length(text) BETWEEN 1 AND 4000", name="chunks_text_length"),
        Index("chunks_tsv_idx", "tsv", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    document_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("documents.id", ondelete="CASCADE"))
    ordinal: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str] = mapped_column(Text)
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))


class AISettings(Base):
    """Exactly one row (id = 1): the model provider the admin chose."""

    __tablename__ = "ai_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ai_settings_single_row"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    api_key_encrypted: Mapped[bytes] = mapped_column(LargeBinary)


class UnansweredQuestion(Base):
    """A question the files could not answer, so the admin knows what to add.

    Deliberately anonymous: no visitor, no address, no time of day. The same question on the same
    day is one row with a count. Free text can still hold personal details a visitor typed.
    """

    __tablename__ = "unanswered_questions"
    __table_args__ = (
        CheckConstraint("char_length(question) BETWEEN 1 AND 1000", name="unanswered_question_length"),
        Index(
            "unanswered_same_question_key",
            "asked_on",
            text("md5(lower(btrim(regexp_replace(question, '\\s+', ' ', 'g'))))"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    asked_on: Mapped[date] = mapped_column(Date)
    question: Mapped[str] = mapped_column(Text)
    times_asked: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
