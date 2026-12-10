# LibraChat

LibraChat is an AI-powered virtual librarian for college libraries. It answers
from uploaded library materials and supports books, syllabi, reference
materials, guidelines, and other academic resources. It is not a
general-purpose chatbot.

## Current capabilities

- FastAPI backend with bcrypt/JWT authentication and student/admin access
  controls.
- Book and resource APIs, plus admin-only PDF ingestion.
- RAG with Gemini embeddings, PostgreSQL pgvector support, and a JSON-backed
  SQLite development fallback.
- Similarity threshold and top-k settings, optional department/semester/type
  filters, and source citations in chatbot responses.
- A database connectivity endpoint at `/health` and exact-origin CORS
  configuration for browser clients.
- Frontend directories are still placeholders; no React application exists.

## Technology

- **Backend:** FastAPI, SQLAlchemy, Alembic
- **Database:** SQLite for local development; Supabase PostgreSQL with
  pgvector for deployment
- **Authentication:** JWT with bcrypt password hashing
- **AI:** Google Gemini for embeddings and answer generation
- **Frontend:** React.js and Tailwind CSS (future phase)

## Run the backend

Create and activate a project-local environment, then install dependencies:

```bash
python -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
```

Set `DATABASE_URL` (or `SUPABASE_DATABASE_URL`), a private `JWT_SECRET` of at
least 32 bytes, and `GEMINI_API_KEY`. For local SQLite, use
`DATABASE_URL=sqlite:///./librachat.db`. From `backend/`, apply migrations and
start the API:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; OpenAPI documentation is at
`http://127.0.0.1:8000/docs`.

## RAG operations and tests

Set `RAG_TOP_K` and `RAG_RELEVANCE_THRESHOLD` in `backend/.env` to tune
retrieval. The initial recommended threshold is `0.5`; see
[backend/README.md](./backend/README.md) for calibration guidance and the
re-embedding utility. For Supabase setup, migrations, and the production
smoke-test checklist, see [docs/supabase-deployment.md](./docs/supabase-deployment.md).

Run backend tests without contacting Gemini or Supabase:

```bash
cd backend
python -m unittest discover -s tests -v
```

## Development phases

Phases 1–10 established the backend foundation, database/authentication,
library APIs, document ingestion, vector search, citations, and RAG relevance
controls. Phase 10.5 validates the ingestion/retrieval pipeline, provides
existing-chunk re-embedding and an evaluation dataset, and prepares
Supabase/pgvector production verification. Frontend development is the next
phase.
