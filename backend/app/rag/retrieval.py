import logging
from collections.abc import Mapping

from sqlalchemy.orm import Session

from app.core.config import RAG_RELEVANCE_THRESHOLD, RAG_TOP_K
from app.embeddings.embedding_service import embed_query
from app.vector_store.sqlalchemy_store import SQLAlchemyVectorStore
from app.vector_store.store import VectorSearchResult, VectorStore

logger = logging.getLogger(__name__)


async def retrieve_context(
    question: str,
    *,
    db: Session,
    vector_store: VectorStore | None = None,
    limit: int = RAG_TOP_K,
    min_score: float = RAG_RELEVANCE_THRESHOLD,
    filters: Mapping[str, str] | None = None,
) -> list[VectorSearchResult]:
    if not question.strip():
        raise ValueError("Question must not be empty.")
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50.")
    if not 0.0 <= min_score <= 1.0:
        raise ValueError("min_score must be between 0 and 1.")

    query_embedding = await embed_query(question)
    if vector_store is None:
        vector_store = SQLAlchemyVectorStore(db)
    candidates = await vector_store.search(
        query_embedding,
        limit=limit,
        filters=filters,
    )
    logger.debug(
        "RAG candidates (top_k=%d, threshold=%.3f): %s",
        limit,
        min_score,
        [
            {
                "title": (
                    result.metadata.get("title", "Library resource")
                    .replace("\n", " ")
                    .replace("\r", " ")[:120]
                ),
                "score": round(result.score, 4),
                "relevant": result.score >= min_score,
            }
            for result in candidates
        ],
    )
    return [result for result in candidates if result.score >= min_score]
