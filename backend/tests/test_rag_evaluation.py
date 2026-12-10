import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import GEMINI_EMBEDDING_DIMENSIONS, RAG_RELEVANCE_THRESHOLD
from app.rag.retrieval import retrieve_context
from app.vector_store.store import VectorSearchResult, VectorStore

EVALUATION_DATASET = (
    Path(__file__).parent / "fixtures" / "rag_evaluation.json"
)


class RAGEvaluationTests(unittest.IsolatedAsyncioTestCase):
    async def test_retrieval_matches_labeled_dataset(self) -> None:
        cases = json.loads(EVALUATION_DATASET.read_text(encoding="utf-8"))
        query_embedding = [0.1] * GEMINI_EMBEDDING_DIMENSIONS

        for case in cases:
            with self.subTest(case=case["name"]):
                candidates = [
                    VectorSearchResult(
                        chunk_id=str(uuid4()),
                        document_id=str(uuid4()),
                        chunk_index=0,
                        text=f"Context from {candidate['title']}",
                        score=candidate["score"],
                        metadata={"title": candidate["title"]},
                    )
                    for candidate in case["candidates"]
                ]
                vector_store = Mock(spec=VectorStore)
                vector_store.search = AsyncMock(return_value=candidates)
                with patch(
                    "app.rag.retrieval.embed_query",
                    new=AsyncMock(return_value=query_embedding),
                ):
                    retrieved = await retrieve_context(
                        case["question"],
                        db=Mock(spec=Session),
                        vector_store=vector_store,
                        limit=5,
                    )

                retrieved_titles = [result.metadata["title"] for result in retrieved]
                self.assertEqual(
                    retrieved_titles,
                    case["expected_relevant_resources"],
                    f"Default threshold is {RAG_RELEVANCE_THRESHOLD}.",
                )
                self.assertTrue(
                    set(case["expected_irrelevant_resources"]).isdisjoint(
                        retrieved_titles
                    )
                )
                if case["expected_behavior"] == "no_library_context":
                    self.assertEqual(retrieved, [])
                else:
                    self.assertTrue(retrieved)


if __name__ == "__main__":
    unittest.main()
