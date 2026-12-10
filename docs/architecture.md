# LibraChat Architecture

## Scope and components

LibraChat is a library-grounded assistant for college resources, not a
general-purpose chatbot. The backend is FastAPI with SQLAlchemy models,
Pydantic schemas, separate routes/services, and bcrypt/JWT authentication.
Student and admin access is checked through the database-backed JWT
dependency; PDF resource uploads require an admin.

PostgreSQL uses Supabase with pgvector. SQLite remains available locally: its
JSON-backed embedding column is searched with a cosine-similarity fallback.
The `DATABASE_URL` environment variable takes precedence over
`SUPABASE_DATABASE_URL`. Secrets and connection strings are provided through
environment configuration and are not committed.

## Document ingestion

1. An administrator uploads a PDF and resource metadata.
2. PyMuPDF extracts text; cleaning and overlapping character chunking prepare
   the content. OCR is not used.
3. Gemini produces 768-dimensional document embeddings.
4. The resource and `ResourceChunk` rows—including text, index, metadata, and
   embedding—are stored in one SQLAlchemy transaction.

The PostgreSQL migration enables pgvector and creates a cosine HNSW index.
Existing chunks with null embeddings can be processed using the
`app.scripts.reembed_chunks` utility.

## Chat and retrieval

1. A student or admin submits an authenticated question, optionally filtered
   by department, semester, or resource type.
2. The backend embeds the question and searches the vector store for up to
   `RAG_TOP_K` candidates.
3. Retrieval calculates cosine similarity, logs candidate titles/scores at
   DEBUG level, and discards results below `RAG_RELEVANCE_THRESHOLD`.
4. Gemini receives only the remaining library context. It is instructed not
   to use outside knowledge, to acknowledge insufficient context, and to cite
   the supplied titles.
5. The response includes the answer and source title/type/chunk objects.
   Inline source-title citations are saved with the answer in chat history.
   When no relevant chunks remain, a fixed unavailable response is returned
   without asking Gemini to answer without evidence.

The default top-k is 5 and the initial similarity threshold is 0.5. Threshold
values should be calibrated using representative, labeled library questions;
the included evaluation dataset is synthetic and is not a production quality
measurement.

## Production verification

The ORM uses `vector(768)`, matching Gemini's configured output dimensionality.
Alembic enables the vector extension and creates the HNSW cosine index.
Offline PostgreSQL SQL compilation and SQLite migration checks can validate
schema generation, but neither proves connectivity or extension privileges on
a real Supabase project. Verify the migration and a small upload/retrieval
smoke test in the deployment environment without sharing credentials.

## Frontend

`frontend/` currently contains only placeholder directories. React/Tailwind
implementation is a future phase.
