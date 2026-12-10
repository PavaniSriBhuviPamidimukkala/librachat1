import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID, uuid4

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.authentication.dependencies import get_current_user
from app.core.config import GEMINI_EMBEDDING_DIMENSIONS
from app.database.database import Base, get_db
from app.embeddings.embedding_service import embed_documents
from app.main import app
from app.models.chat_history import ChatHistory
from app.models.resource import Resource, ResourceChunk
from app.models.user import User
from app.rag.retrieval import retrieve_context
from app.services.gemini_service import generate_answer
from app.vector_store.sqlalchemy_store import SQLAlchemyVectorStore
from app.vector_store.store import VectorSearchResult, VectorStore


class ResourceUploadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        with Session(self.engine, expire_on_commit=False) as db:
            self.admin = User(
                id=uuid4(),
                name="Admin",
                email="admin@example.test",
                password_hash="test",
                role="admin",
            )
            self.student = User(
                id=uuid4(),
                name="Student",
                email="student@example.test",
                password_hash="test",
                role="student",
            )
            db.add_all((self.admin, self.student))
            db.commit()

        def override_db():
            with Session(self.engine, expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        self.pdf_data = self._create_pdf()

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()

    @staticmethod
    def _create_pdf(
        text: str = "Python programming books for the library and academic resources.",
    ) -> bytes:
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), text)
        return document.tobytes()

    def _upload(self, content: bytes, *, title: str = "Python Guide"):
        return self.client.post(
            "/resources/upload",
            data={
                "title": title,
                "department": "CS",
                "semester": "1",
                "type": "book",
            },
            files={"file": ("guide.pdf", content, "application/pdf")},
        )

    def test_upload_requires_admin(self) -> None:
        self.assertEqual(self.client.post("/resources/upload").status_code, 401)

        app.dependency_overrides[get_current_user] = lambda: self.student
        response = self._upload(self.pdf_data)
        self.assertEqual(response.status_code, 403)

    def test_openapi_documents_filters_and_sources_without_embeddings(self) -> None:
        response = self.client.get("/openapi.json")
        self.assertEqual(response.status_code, 200)
        schemas = response.json()["components"]["schemas"]
        self.assertIn("department", schemas["ChatRequest"]["properties"])
        self.assertIn("resource_type", schemas["ChatRequest"]["properties"])
        self.assertIn("sources", schemas["ChatResponse"]["properties"])
        self.assertNotIn("embedding", schemas["ResourceRead"]["properties"])

    def test_admin_upload_persists_chunks_and_embeddings(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.admin
        with patch(
            "app.services.document_ingestion_service.embed_documents",
            new=AsyncMock(
                return_value=[[0.1] * GEMINI_EMBEDDING_DIMENSIONS]
            ),
        ) as embed_documents:
            response = self._upload(self.pdf_data)

        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertNotIn("embedding", result)
        self.assertEqual(result["uploaded_by"], str(self.admin.id))
        self.assertIn("Python programming books", result["content"])
        embed_documents.assert_awaited_once()

        with Session(self.engine) as db:
            resource = db.get(Resource, UUID(result["id"]))
            self.assertIsNotNone(resource)
            self.assertEqual(resource.uploaded_by, self.admin.id)
            self.assertEqual(
                db.scalar(select(func.count()).select_from(ResourceChunk)), 1
            )
            chunk = db.scalar(select(ResourceChunk))
            self.assertEqual(len(chunk.embedding), GEMINI_EMBEDDING_DIMENSIONS)
            self.assertEqual(chunk.chunk_index, 0)
            self.assertEqual(chunk.chunk_metadata["title"], "Python Guide")

            result_chunks = asyncio.run(
                SQLAlchemyVectorStore(db).search(
                    [0.1] * GEMINI_EMBEDDING_DIMENSIONS,
                    limit=1,
                    filters={
                        "department": "CS",
                        "semester": "1",
                        "resource_type": "book",
                    },
                )
            )
            self.assertEqual(len(result_chunks), 1)
            self.assertAlmostEqual(result_chunks[0].score, 1.0)
            excluded_chunks = asyncio.run(
                SQLAlchemyVectorStore(db).search(
                    [0.1] * GEMINI_EMBEDDING_DIMENSIONS,
                    limit=1,
                    filters={"department": "BIO"},
                )
            )
            self.assertEqual(excluded_chunks, [])

    def test_invalid_pdf_is_rejected(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.admin
        response = self._upload(b"not a PDF")
        self.assertEqual(response.status_code, 422)

    def test_chat_uses_retrieved_context_and_saves_history(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.student
        retrieved = VectorSearchResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            chunk_index=0,
            text="Python resources are available.",
            score=0.9,
            metadata={"title": "Python Guide", "department": "CS"},
        )
        with (
            patch(
                "app.routes.chatbot.retrieve_context",
                new=AsyncMock(return_value=[retrieved]),
            ) as retrieve,
            patch(
                "app.routes.chatbot.generate_answer",
                new=AsyncMock(return_value="The uploaded material covers Python."),
            ) as generate,
        ):
            response = self.client.post(
                "/chatbot/query",
                json={
                    "question": "What Python resources are available?",
                    "department": "CS",
                    "semester": "1",
                    "resource_type": "book",
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("[Source: Python Guide]", response.json()["answer"])
        self.assertEqual(
            response.json()["sources"],
            [
                {
                    "title": "Python Guide",
                    "type": "resource",
                    "chunk": "Python resources are available.",
                }
            ],
        )
        retrieve.assert_awaited_once()
        generate.assert_awaited_once()
        self.assertEqual(
            retrieve.await_args.kwargs["filters"],
            {"department": "CS", "semester": "1", "resource_type": "book"},
        )
        context = generate.await_args.kwargs["context"]
        self.assertIn("Title: Python Guide", context[0])
        self.assertIn("Python resources are available.", context[0])
        with Session(self.engine) as db:
            history = db.scalar(select(ChatHistory))
            self.assertIsNotNone(history)
            self.assertIn("[Source: Python Guide]", history.answer)

    def test_chat_empty_retrieval_returns_no_sources(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.student
        with (
            patch(
                "app.routes.chatbot.retrieve_context",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "app.routes.chatbot.generate_answer",
                new=AsyncMock(
                    return_value="The uploaded library resources do not contain this information."
                ),
            ) as generate,
        ):
            response = self.client.post(
                "/chatbot/query",
                json={"question": "What is in the uploaded library?"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["sources"], [])
        self.assertIn("couldn't find relevant information", response.json()["answer"])
        generate.assert_not_awaited()

    def test_chat_requires_authentication(self) -> None:
        response = self.client.post(
            "/chatbot/query",
            json={"question": "What resources are available?"},
        )
        self.assertEqual(response.status_code, 401)

    def test_pdf_upload_to_retrieval_and_sources_end_to_end(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.admin
        matching_vector = [1.0] + [0.0] * (GEMINI_EMBEDDING_DIMENSIONS - 1)
        with patch(
            "app.services.document_ingestion_service.embed_documents",
            new=AsyncMock(side_effect=[[matching_vector], [matching_vector]]),
        ) as embed_documents:
            first = self._upload(
                self._create_pdf("Python programming fundamentals."),
                title="Python Guide",
            )
            second = self._upload(
                self._create_pdf("Python syllabus and course references."),
                title="Python Syllabus",
            )

        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 201, second.text)
        self.assertIn("Python programming fundamentals", first.json()["content"])
        self.assertEqual(embed_documents.await_count, 2)

        app.dependency_overrides[get_current_user] = lambda: self.student
        with (
            patch(
                "app.rag.retrieval.embed_query",
                new=AsyncMock(return_value=matching_vector),
            ),
            patch(
                "app.routes.chatbot.generate_answer",
                new=AsyncMock(return_value="The resources describe Python."),
            ),
        ):
            relevant_response = self.client.post(
                "/chatbot/query",
                json={"question": "What do the Python resources cover?"},
            )

        self.assertEqual(relevant_response.status_code, 200, relevant_response.text)
        relevant_sources = relevant_response.json()["sources"]
        self.assertEqual(
            {source["title"] for source in relevant_sources},
            {"Python Guide", "Python Syllabus"},
        )
        self.assertIn("[Source: Python Guide]", relevant_response.json()["answer"])
        self.assertIn("[Source: Python Syllabus]", relevant_response.json()["answer"])

        unrelated_vector = [0.0, 1.0] + [0.0] * (GEMINI_EMBEDDING_DIMENSIONS - 2)
        with (
            patch(
                "app.rag.retrieval.embed_query",
                new=AsyncMock(return_value=unrelated_vector),
            ),
            patch(
                "app.routes.chatbot.generate_answer",
                new=AsyncMock(),
            ) as generate_answer_mock,
        ):
            unrelated_response = self.client.post(
                "/chatbot/query",
                json={"question": "Who won yesterday's football match?"},
            )

        self.assertEqual(unrelated_response.status_code, 200, unrelated_response.text)
        self.assertEqual(unrelated_response.json()["sources"], [])
        self.assertIn("couldn't find relevant information", unrelated_response.json()["answer"])
        generate_answer_mock.assert_not_awaited()


class RetrievalServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_retrieval_embeds_query_and_searches_vector_store(self) -> None:
        result = VectorSearchResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            chunk_index=2,
            text="Relevant library context.",
            score=0.8,
            metadata={"title": "Library handbook"},
        )
        vector_store = Mock(spec=VectorStore)
        vector_store.search = AsyncMock(return_value=[result])
        query_embedding = [0.25] * GEMINI_EMBEDDING_DIMENSIONS

        with patch(
            "app.rag.retrieval.embed_query",
            new=AsyncMock(return_value=query_embedding),
        ) as embed_query:
            retrieved = await retrieve_context(
                "library policies",
                db=Mock(spec=Session),
                vector_store=vector_store,
            )

        self.assertEqual(retrieved, [result])
        embed_query.assert_awaited_once_with("library policies")
        vector_store.search.assert_awaited_once_with(
            query_embedding,
            limit=5,
            filters=None,
        )

    async def test_retrieval_rejects_irrelevant_results_and_passes_filters(self) -> None:
        relevant = VectorSearchResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            chunk_index=0,
            text="Relevant",
            score=0.82,
        )
        irrelevant = VectorSearchResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            chunk_index=0,
            text="Unrelated",
            score=0.21,
        )
        vector_store = Mock(spec=VectorStore)
        vector_store.search = AsyncMock(return_value=[relevant, irrelevant])
        filters = {"department": "CS", "semester": "2"}

        with patch(
            "app.rag.retrieval.embed_query",
            new=AsyncMock(return_value=[0.1] * GEMINI_EMBEDDING_DIMENSIONS),
        ):
            retrieved = await retrieve_context(
                "data structures",
                db=Mock(spec=Session),
                vector_store=vector_store,
                limit=3,
                min_score=0.5,
                filters=filters,
            )

        self.assertEqual(retrieved, [relevant])
        vector_store.search.assert_awaited_once_with(
            [0.1] * GEMINI_EMBEDDING_DIMENSIONS,
            limit=3,
            filters=filters,
        )

    async def test_retrieval_handles_empty_context(self) -> None:
        vector_store = Mock(spec=VectorStore)
        vector_store.search = AsyncMock(return_value=[])
        with patch(
            "app.rag.retrieval.embed_query",
            new=AsyncMock(return_value=[0.1] * GEMINI_EMBEDDING_DIMENSIONS),
        ):
            retrieved = await retrieve_context(
                "missing topic",
                db=Mock(spec=Session),
                vector_store=vector_store,
            )
        self.assertEqual(retrieved, [])


class EmbeddingServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_embedding_call_is_mocked_and_dimensioned(self) -> None:
        class FakeModels:
            calls = []

            async def embed_content(self, **kwargs):
                self.calls.append(kwargs)
                return SimpleNamespace(
                    embeddings=[
                        SimpleNamespace(
                            values=[0.5] * GEMINI_EMBEDDING_DIMENSIONS
                        )
                        for _ in kwargs["contents"]
                    ]
                )

        models = FakeModels()
        client = SimpleNamespace(aio=SimpleNamespace(models=models))
        with patch(
            "app.embeddings.embedding_service.get_gemini_client",
            return_value=client,
        ):
            embeddings = await embed_documents(["library chunk"])

        self.assertEqual(len(embeddings[0]), GEMINI_EMBEDDING_DIMENSIONS)
        config = models.calls[0]["config"]
        self.assertEqual(config.output_dimensionality, GEMINI_EMBEDDING_DIMENSIONS)
        self.assertEqual(config.task_type, "RETRIEVAL_DOCUMENT")


class GeminiPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_requires_library_context_and_source_citations(self) -> None:
        class FakeModels:
            request = None

            async def generate_content(self, **kwargs):
                self.request = kwargs
                return SimpleNamespace(text="Grounded answer.")

        models = FakeModels()
        client = SimpleNamespace(aio=SimpleNamespace(models=models))
        with patch(
            "app.services.gemini_service.get_gemini_client",
            return_value=client,
        ):
            await generate_answer(
                "What does this resource say?",
                context=["Title: Guide\n[Source: Guide]\nContent: The answer."],
            )

        instruction = models.request["config"].system_instruction
        self.assertIn("only from the retrieved library context", instruction)
        self.assertIn("do not guess", instruction)
        self.assertIn("[Source: title]", instruction)


if __name__ == "__main__":
    unittest.main()
