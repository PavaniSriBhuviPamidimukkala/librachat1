import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import GEMINI_EMBEDDING_DIMENSIONS
from app.database.database import Base
from app.embeddings.embedding_service import EmbeddingServiceError
from app.models.resource import Resource, ResourceChunk
from app.scripts.reembed_chunks import ReembeddingError, reembed_missing_chunks


class ReembedChunksTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.resource_id = uuid4()
        self.embedded_vector = [0.25] * GEMINI_EMBEDDING_DIMENSIONS
        with Session(self.engine) as db:
            db.add(
                Resource(
                    id=self.resource_id,
                    title="Evaluation resource",
                    type="guide",
                )
            )
            db.add_all(
                (
                    ResourceChunk(
                        id=uuid4(),
                        resource_id=self.resource_id,
                        chunk_index=0,
                        chunk_text="First missing chunk",
                    ),
                    ResourceChunk(
                        id=uuid4(),
                        resource_id=self.resource_id,
                        chunk_index=1,
                        chunk_text="Second missing chunk",
                    ),
                    ResourceChunk(
                        id=uuid4(),
                        resource_id=self.resource_id,
                        chunk_index=2,
                        chunk_text="Already embedded chunk",
                        embedding=self.embedded_vector,
                    ),
                )
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    async def test_batches_only_missing_chunks_and_is_idempotent(self) -> None:
        vector = [0.5] * GEMINI_EMBEDDING_DIMENSIONS
        with (
            Session(self.engine, expire_on_commit=False) as db,
            patch(
                "app.scripts.reembed_chunks.embed_documents",
                new=AsyncMock(return_value=[vector]),
            ) as embed_documents,
        ):
            summary = await reembed_missing_chunks(db, batch_size=1)
            self.assertEqual(summary.batches, 2)
            self.assertEqual(summary.embeddings_stored, 2)
            self.assertEqual(summary.chunks_skipped, 0)
            self.assertEqual(embed_documents.await_count, 2)

            embed_documents.reset_mock()
            second_run = await reembed_missing_chunks(db, batch_size=1)

        self.assertEqual(second_run.batches, 0)
        self.assertEqual(second_run.embeddings_stored, 0)
        embed_documents.assert_not_awaited()
        with Session(self.engine) as db:
            chunks = list(db.scalars(select(ResourceChunk).order_by(ResourceChunk.chunk_index)))
            self.assertEqual(len(chunks), 3)
            self.assertTrue(all(chunk.embedding is not None for chunk in chunks))

    async def test_provider_failure_leaves_batch_unmodified(self) -> None:
        with (
            Session(self.engine, expire_on_commit=False) as db,
            patch(
                "app.scripts.reembed_chunks.embed_documents",
                new=AsyncMock(side_effect=EmbeddingServiceError("provider unavailable")),
            ),
        ):
            with self.assertRaises(ReembeddingError):
                await reembed_missing_chunks(db, batch_size=2)

        with Session(self.engine) as db:
            chunks = list(db.scalars(select(ResourceChunk)))
        self.assertEqual(sum(chunk.embedding is None for chunk in chunks), 2)
