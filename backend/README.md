# LibraChat Backend

## Purpose

The backend provides the API foundation for LibraChat, a virtual librarian
focused on college-library content such as books, syllabi, reference
materials, library guidelines, and academic resources.

## Architecture

```text
app/
├── main.py             FastAPI application and root health endpoint
├── core/               Application configuration
├── routes/             API route modules for auth, chatbot, books, and resources
├── models/             SQLAlchemy library and user models
├── schemas/            Request and response validation
├── services/           Authentication, catalog, and Gemini logic
├── database/           SQLAlchemy engine and session dependencies
├── alembic/            Versioned database migrations
├── authentication/     Password, JWT, and authorization helpers
├── document_processing/ PDF extraction and text preparation
├── rag/                Chunking and metadata-aware retrieval
├── embeddings/         Gemini embedding service
└── vector_store/       pgvector and SQLite vector-store implementation
```

The API provides `GET /`, which returns:

```json
{"message": "LibraChat Backend Running"}
```

Configure `DATABASE_URL` or `SUPABASE_DATABASE_URL` for the database.
`DATABASE_URL` takes precedence. SQLite remains supported for local
development. Gemini is configured through `GEMINI_API_KEY`.

## Install dependencies

From the repository root, create and activate a project-local virtual
environment:

```bash
python -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
```

On Windows PowerShell, activate it with:

```powershell
backend\.venv\Scripts\Activate.ps1
```

## Configure and run

Copy the example configuration. Set either database URL and a private JWT
secret (at least 32 bytes). Keep `.env` out of source control:

```bash
cp backend/.env.example backend/.env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

For local SQLite, set `DATABASE_URL=sqlite:///./librachat.db`. To use Supabase,
set `SUPABASE_DATABASE_URL` to the connection string from the Supabase project
and leave `DATABASE_URL` empty (or set `DATABASE_URL` directly). Put the
generated value in `JWT_SECRET`, then run from the repository root:

```bash
cd backend
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; interactive documentation
is at `http://127.0.0.1:8000/docs`.

`GET /health` checks database connectivity and returns HTTP 503 with a
generic message if it cannot connect. Configure comma-separated exact browser
origins with `CORS_ORIGINS`; wildcard origins are rejected. Set this only to
trusted origins, and keep it empty when browser cross-origin access is not
needed. See [the Supabase deployment guide](../docs/supabase-deployment.md)
before configuring a production database.

## Authentication

- `POST /auth/register` creates a student account.
- `POST /auth/login` verifies credentials and returns a short-lived JWT.
- Protected routes can use role dependencies from
  `app/authentication/dependencies.py`.

## Chatbot

- `POST /chatbot/query` requires a valid bearer JWT.
- The endpoint supports optional `department`, `semester`, and
  `resource_type` filters.
- It retrieves up to `RAG_TOP_K` chunks and excludes results below
  `RAG_RELEVANCE_THRESHOLD`, both configurable in `backend/.env`.
- Responses include source title, type, and retrieved chunk. Successful
  answers and source citations are saved to the authenticated user's chat
  history.
- Gemini is instructed to answer only from retrieved library context, state
  when it is insufficient, avoid unsupported claims, and cite supplied source
  titles. If retrieval is empty, the API returns a fixed unavailable response
  without calling Gemini.
- Set `GEMINI_API_KEY` in `backend/.env`; missing configuration returns a
  service-unavailable response.

## RAG and vector search

- `document_processing/` extracts text from PDFs and prepares cleaned text;
  scanned PDFs are not OCR-processed.
- `rag/chunking.py` splits prepared text into overlapping character chunks.
- `embeddings/` creates 768-dimensional Gemini embeddings for documents and
  queries.
- `vector_store/` persists vectors in PostgreSQL pgvector and uses cosine
  similarity against JSON-backed vectors for local SQLite development.
- PostgreSQL migrations enable pgvector and create an HNSW cosine index.
  Apply pending migrations with `alembic upgrade head`.
- Existing Phase 8 chunks have no vectors; re-embed or re-upload them before
  they can be retrieved.

## Re-embed existing chunks

Set `DATABASE_URL` or `SUPABASE_DATABASE_URL` and `GEMINI_API_KEY`, then run
from `backend/`:

```bash
python -m app.scripts.reembed_chunks
```

The utility selects only `resource_chunks` rows whose embedding is null,
processes them in batches of `RAG_REEMBED_BATCH_SIZE` (default 32), and
conditionally updates each still-null embedding. Override the batch size with
`--batch-size 16`. Completed batches are committed independently; a provider
failure logs an error and exits non-zero without storing the failed batch.
Progress logs contain counts, not chunk text or API keys. Run one utility
process at a time to avoid redundant provider calls.

## RAG evaluation and tuning

The small labeled dataset is in `tests/fixtures/rag_evaluation.json`. It
covers relevant results, irrelevant results, multiple matching resources, and
questions with no relevant library context. Run it without external services:

```bash
python -m unittest discover -s tests -p 'test_rag_evaluation.py' -v
```

Embedding and vector calls in the full test suite are mocked. The dataset
validates threshold behavior; its scores are synthetic, not a measured
production benchmark.

`RAG_RELEVANCE_THRESHOLD` accepts values from 0 to 1; start at `0.5`. Raising
the threshold reduces weak matches but may hide relevant content; lowering it
increases recall and can admit unrelated chunks. Use labeled questions from
the actual collection to tune in small increments (for example, compare
`0.45`, `0.5`, and `0.6`). `RAG_TOP_K` accepts values from 1 to 50 and defaults
to 5. Retrieval score diagnostics include source title, rounded cosine score,
and whether the threshold accepted it. Enable them with:

```bash
uvicorn app.main:app --log-level debug
```

Diagnostics omit questions, chunk text, embeddings, and credentials.

## Library APIs

- `GET /books` and `GET /books/search` are available to students and admins.
- `POST /books`, `PUT /books/{id}`, and `DELETE /books/{id}` are admin-only.
- `GET /resources` is available to students and admins.
- `POST /resources` and `PUT /resources/{id}` are admin-only.

Book and resource data is stored in the local SQLAlchemy-backed database for
development. Search supports title, author, department, and semester filters.
Resource uploads remain admin-only; chatbot requests require an authenticated
student or admin account. Embeddings are not exposed through API response
schemas.

## Database migrations

From `backend/`, with the database URL set in the environment or `.env`:

```bash
alembic revision --autogenerate -m "Describe schema change"
alembic upgrade head
```

For a fresh database, apply the checked-in initial migration with
`alembic upgrade head`. Review each generated migration before applying it.
The migration history creates users, books, resources, chat history, resource
chunks, and pgvector columns/indexes. Application startup only initializes
tables automatically for SQLite; PostgreSQL schemas are managed by Alembic.
The pgvector migration enables the extension, stores 768-dimensional vectors,
and creates an HNSW cosine index. PostgreSQL migration SQL can be compiled
offline and the migration chain checked locally with SQLite. These checks do
not verify a live Supabase connection or extension permissions. Before
production, configure the Supabase connection string in the deployment
environment, apply `alembic upgrade head`, then smoke-test upload and
similarity search without exposing credentials.
