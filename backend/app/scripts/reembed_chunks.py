import argparse
import asyncio
import logging
import math
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import JSON, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import (
    DATABASE_URL,
    GEMINI_EMBEDDING_DIMENSIONS,
    RAG_REEMBED_BATCH_SIZE,
)
from app.database.database import create_database_engine
from app.embeddings.embedding_service import (
    EmbeddingServiceError,
    embed_documents,
)
from app.models.resource import ResourceChunk
from app.services.gemini_service import GeminiConfigurationError

logger = logging.getLogger(__name__)


def _missing_embedding_condition(db: Session) -> ColumnElement[bool]:
    condition = ResourceChunk.embedding.is_(None)
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        return or_(condition, ResourceChunk.embedding == JSON.NULL)
    return condition


class ReembeddingError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReembeddingSummary:
    batches: int
    embeddings_stored: int
    chunks_skipped: int


def _parse_batch_size(value: str) -> int:
    try:
        batch_size = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("batch size must be an integer.") from exc
    if not 1 <= batch_size <= 500:
        raise argparse.ArgumentTypeError("batch size must be between 1 and 500.")
    return batch_size


async def reembed_missing_chunks(
    db: Session,
    *,
    batch_size: int = RAG_REEMBED_BATCH_SIZE,
) -> ReembeddingSummary:
    if not 1 <= batch_size <= 500:
        raise ValueError("batch_size must be between 1 and 500.")

    batches = 0
    embeddings_stored = 0
    chunks_skipped = 0

    while True:
        statement = (
            select(ResourceChunk.id, ResourceChunk.chunk_text)
            .where(_missing_embedding_condition(db))
            .order_by(ResourceChunk.id)
            .limit(batch_size)
        )
        try:
            chunks = list(db.execute(statement))
            db.rollback()
        except SQLAlchemyError as exc:
            db.rollback()
            raise ReembeddingError("Unable to read chunks needing embeddings.") from exc

        if not chunks:
            break
        if any(not chunk_text.strip() for _, chunk_text in chunks):
            raise ReembeddingError("A chunk selected for re-embedding is empty.")

        batches += 1
        try:
            embeddings = await embed_documents([chunk_text for _, chunk_text in chunks])
        except (EmbeddingServiceError, GeminiConfigurationError) as exc:
            raise ReembeddingError(
                f"Embedding service failed on batch {batches}; that batch was not stored."
            ) from exc

        if len(embeddings) != len(chunks) or any(
            len(embedding) != GEMINI_EMBEDDING_DIMENSIONS
            or not all(math.isfinite(value) for value in embedding)
            for embedding in embeddings
        ):
            raise ReembeddingError(
                f"Embedding service returned invalid vectors for batch {batches}."
            )

        batch_stored = 0
        batch_skipped = 0
        try:
            for (chunk_id, _), embedding in zip(chunks, embeddings, strict=True):
                result = db.execute(
                    update(ResourceChunk)
                    .where(
                        ResourceChunk.id == UUID(str(chunk_id)),
                        _missing_embedding_condition(db),
                    )
                    .values(embedding=embedding)
                )
                if result.rowcount == 1:
                    batch_stored += 1
                elif result.rowcount == 0:
                    batch_skipped += 1
                else:
                    raise ReembeddingError(
                        "Could not verify whether a chunk embedding was stored."
                    )
            db.commit()
        except (SQLAlchemyError, ReembeddingError) as exc:
            db.rollback()
            raise ReembeddingError(
                f"Database write failed on batch {batches}; that batch was rolled back."
            ) from exc

        embeddings_stored += batch_stored
        chunks_skipped += batch_skipped
        logger.info(
            "Re-embedding batch %d complete: %d stored, %d concurrently skipped.",
            batches,
            batch_stored,
            batch_skipped,
        )

    return ReembeddingSummary(
        batches=batches,
        embeddings_stored=embeddings_stored,
        chunks_skipped=chunks_skipped,
    )


async def _run(batch_size: int) -> ReembeddingSummary:
    if not DATABASE_URL:
        raise ReembeddingError(
            "Set DATABASE_URL or SUPABASE_DATABASE_URL before re-embedding."
        )
    with Session(create_database_engine(), expire_on_commit=False) as db:
        return await reembed_missing_chunks(db, batch_size=batch_size)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate Gemini embeddings for resource chunks that lack them."
    )
    parser.add_argument(
        "--batch-size",
        type=_parse_batch_size,
        default=RAG_REEMBED_BATCH_SIZE,
        help="Chunks per database processing batch (default: RAG_REEMBED_BATCH_SIZE).",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        summary = asyncio.run(_run(args.batch_size))
    except (ReembeddingError, GeminiConfigurationError, EmbeddingServiceError) as exc:
        logger.error("Re-embedding stopped: %s", exc)
        return 1
    except SQLAlchemyError as exc:
        logger.error("Re-embedding database operation failed (%s).", type(exc).__name__)
        return 1

    logger.info(
        "Re-embedding finished: %d batches, %d vectors stored, %d chunks skipped.",
        summary.batches,
        summary.embeddings_stored,
        summary.chunks_skipped,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
