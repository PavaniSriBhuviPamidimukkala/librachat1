# Supabase deployment and smoke-test guide

This guide prepares the backend to use Supabase PostgreSQL. A **migration**
is a versioned database change that creates or updates tables and indexes.
**pgvector** is a PostgreSQL extension that stores numeric embeddings and
supports similarity search. A **smoke test** is a small end-to-end check that
the main production path works.

No Supabase project or credentials are configured in this checkout. The
commands below are intended to be run by the project owner in their own
terminal. Do not send database passwords, JWTs, or Gemini keys in chat.

## 1. Create a Supabase project

1. Sign in to Supabase and create a project for LibraChat.
2. Choose a region near the backend deployment.
3. Generate and save a strong database password in an approved password
   manager. This is the PostgreSQL password, not a Supabase `anon` or
   `service_role` API key.
4. Wait for the project database to finish provisioning.

Keep the database password private. It belongs only in the backend's
environment configuration or deployment secret manager; never put it in
frontend code, Git, screenshots, logs, or a support request.

## 2. Enable and verify pgvector

In the Supabase Dashboard, open **Database → Extensions**, find `vector`, and
enable it. pgvector is required by the migration's `vector(768)` column,
cosine-distance operator, and HNSW index.

Verify from **SQL Editor**:

```sql
select extname, extversion
from pg_extension
where extname = 'vector';
```

The query should return one row. The Alembic migration also runs
`CREATE EXTENSION IF NOT EXISTS vector`; enabling the extension first makes
the database requirement explicit and helps reveal extension-permission
problems before deploying the application.

## 3. Configure the backend environment

From the repository root, create a local environment file:

```bash
cp backend/.env.example backend/.env
```

In `backend/.env`, set:

```dotenv
DATABASE_URL=
SUPABASE_DATABASE_URL=postgresql://postgres:<DATABASE_PASSWORD>@db.<PROJECT_REF>.supabase.co:5432/postgres?sslmode=require
GEMINI_API_KEY=<YOUR_GEMINI_API_KEY>
JWT_SECRET=<A_RANDOM_SECRET_AT_LEAST_32_BYTES>
CORS_ORIGINS=https://<YOUR_FRONTEND_ORIGIN>
RAG_TOP_K=5
RAG_RELEVANCE_THRESHOLD=0.5
RAG_REEMBED_BATCH_SIZE=32
```

Replace placeholders with values from the Supabase project and secret
manager. Do not keep the angle brackets. The Dashboard's **Connect** panel
provides connection URIs and hostnames.

Supabase offers three connection types:

- **Direct connection:** connects the backend straight to PostgreSQL, usually
  on port `5432`. It has no pooler between the app and database and is the
  preferred choice for Alembic migrations. Some hosting networks do not
  support the IPv6 address used by the direct endpoint.
- **Session pooler:** uses a connection pool but keeps one database session
  assigned for the lifetime of a client connection. Use this for a long-lived
  API runtime when direct networking is unavailable; it is also suitable for
  migrations if the direct endpoint cannot be reached.
- **Transaction pooler:** shares backend connections between transactions.
  It is aimed at short-lived/serverless clients and does not preserve all
  session state. It is not the recommended choice for this SQLAlchemy API,
  and should not be used for Alembic migrations.

Use the **direct URI for migrations** whenever reachable. For the API runtime,
use direct if the host supports it, otherwise use the **session pooler URI**.
Only consider the transaction pooler for runtime after testing the app and
driver against it. Copy the URI and username from Supabase rather than
guessing the pooler hostname or port.

The driver accepts `postgresql://` and converts it to the installed
`psycopg2` driver. If entering a URI manually, URL-encode special characters
in the password, keep `sslmode=require`, and preserve the database name and
pooler username supplied by Supabase. `DATABASE_URL` takes precedence over
`SUPABASE_DATABASE_URL`; leave it empty when using the latter.

Configuration terms:

- `DATABASE_URL`: optional primary database URI. It overrides
  `SUPABASE_DATABASE_URL` when both are non-empty.
- `SUPABASE_DATABASE_URL`: private PostgreSQL connection URI used by the
  backend and Alembic.
- `GEMINI_API_KEY`: server-side key required to embed documents and answer
  questions.
- `JWT_SECRET`: private signing secret for login tokens; use a random value,
  not the database password.
- `CORS_ORIGINS`: comma-separated, exact browser origins allowed to call the
  API. Include scheme and host, with no trailing slash. Wildcards are
  rejected. Keep this empty if only non-browser clients call the API.
- `RAG_TOP_K` and `RAG_RELEVANCE_THRESHOLD`: retrieval tuning settings.

`backend/.env` is local-only and must not be committed. For deployment, add
the same values through the hosting provider's secret/environment settings.
Do not use Supabase frontend API keys as `DATABASE_URL`.

Generate a signing secret locally with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Copy the result directly into the backend secret configuration. Never include
the generated value in a support request or commit.

## 4. Apply Alembic migrations

From the repository root, activate the project's backend environment and
apply migrations:

```bash
cd backend
source .venv/bin/activate
alembic history
alembic upgrade head
alembic current
```

`alembic history` lists the checked-in migration chain. `alembic upgrade
head` applies it to the configured database, including the pgvector
extension, 768-dimensional embedding column, and cosine HNSW index.
`alembic current` should show the latest revision. Run this once per
environment before starting API instances. Do not run `Base.metadata.create_all`
against Supabase; production schema changes are managed by Alembic.

If the migration fails, stop and read the full error before retrying. Common
causes are an incorrect URI/password, network access rules, extension
permissions, using an unsupported transaction pooler, or an incomplete prior
migration. Do not manually mark a migration as applied.

The current configuration uses the same database URL for the API and
Alembic. That role therefore needs schema-change permissions to run
migrations. Treat this as a deployment limitation: for a long-lived
production service, separate the runtime role (table read/write only) from
the migration role (DDL permissions) before inviting users. The repository
does not yet configure separate runtime and migration URLs.

## 5. Verify the schema

In Supabase **SQL Editor**, confirm the required tables and migration ledger:

```sql
select table_schema, table_name
from information_schema.tables
where table_schema = 'public'
  and table_name in (
    'users',
    'books',
    'resources',
    'resource_chunks',
    'chat_history',
    'alembic_version'
  )
order by table_name;
```

Confirm the vector column's dimension:

```sql
select table_schema, table_name, column_name,
       format_type(a.atttypid, a.atttypmod) as column_type
from information_schema.columns c
join pg_namespace n on n.nspname = c.table_schema
join pg_class t on t.relnamespace = n.oid and t.relname = c.table_name
join pg_attribute a on a.attrelid = t.oid and a.attname = c.column_name
where n.nspname = 'public'
  and c.table_name = 'resource_chunks'
  and c.column_name = 'embedding';
```

The expected type is `vector(768)`. Confirm the HNSW index:

```sql
select indexname, indexdef
from pg_indexes
where schemaname = 'public'
  and tablename = 'resource_chunks'
  and indexname = 'ix_resource_chunks_embedding_hnsw';
```

The index definition should use `hnsw` and `vector_cosine_ops`. A table with
zero rows is normal before upload.

## 6. Start the API and check readiness

Continue from `backend/`:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

From another terminal, set the API URL and check the database health endpoint:

```bash
export API_BASE_URL=http://127.0.0.1:8000
curl -i "$API_BASE_URL/health"
```

Expected response:

```json
{"status":"ok","database":"ok"}
```

`/health` runs `SELECT 1`; it verifies that the application can open a
database connection, not that every migration is correct. The schema checks
above and the smoke test below verify those separately. A failure returns
HTTP 503 with a generic message; the server log includes only the exception
class, not the connection string.

FastAPI's API documentation is available at
`$API_BASE_URL/docs`, and its schema at `$API_BASE_URL/openapi.json`. The docs
should list `/auth/register`, `/auth/login`, `/resources/upload`,
`/chatbot/query`, and `/health`. Do not enter real credentials in a shared
computer or record screenshots containing access tokens.

## 7. Prepare an admin account

Public registration intentionally creates student accounts only. To create
the test admin safely:

1. Register a controlled test account through `POST /auth/register` in
   `/docs`.
2. In the Supabase SQL Editor, promote only that account:

   ```sql
   update public.users
   set role = 'admin'
   where email = 'your-controlled-test-account@example.edu'
   returning id, email, role;
   ```

3. Confirm exactly one row was returned with role `admin`.
4. Log in using `POST /auth/login` and use the returned bearer token for the
   upload test.

Do not promote a student account without the owner's explicit approval.
Remove or demote the temporary test admin after smoke testing if it is not
needed.

## 8. Production smoke test

Use a small, non-sensitive, text-based PDF that is appropriate for the library
and within the 10 MB limit. OCR is not supported. These requests cause real
Gemini API calls and may incur usage charges.

### Admin: login and upload

In `/docs`, log in at `POST /auth/login`, click **Authorize**, and enter
`Bearer <access_token>`. Then submit `POST /resources/upload` with:

- `file`: the sample PDF
- `title`: a unique title such as `Deployment Smoke Test`
- `department`: a valid department label
- `semester`: a valid semester label
- `type`: `guide`

Expected result: HTTP 201 and a resource response with extracted content.
The backend extracts text, chunks it, asks Gemini for document embeddings,
and stores the resource and vector chunks in one database transaction.

Check that chunks were stored:

```sql
select r.title, count(c.id) as chunk_count,
       count(c.embedding) as embedded_chunk_count
from public.resources r
left join public.resource_chunks c on c.resource_id = r.id
where r.title = 'Deployment Smoke Test'
group by r.id, r.title;
```

Both counts should be greater than zero and equal. Embeddings are never
returned by the resource API.

### Student: login, retrieve, and cite

1. Register or use a controlled student account. Public registration creates
   the student role.
2. Log in at `POST /auth/login`, authorize with its bearer token.
3. Submit `POST /chatbot/query` with a question answered by the uploaded PDF,
   for example:

   ```json
   {"question":"Summarize the main topic of the Deployment Smoke Test guide"}
   ```

Expected result: HTTP 200, a grounded answer, and a non-empty `sources` list
containing the uploaded title and retrieved chunk. The request creates a
query embedding, performs pgvector cosine similarity search, sends the
accepted context to Gemini, then stores chat history.
4. Ask an unrelated question. Expected result: a polite unavailable response
   and `sources: []`; Gemini is not called without retrieved context.
5. In SQL Editor, confirm chat history was saved:

   ```sql
   select question, answer, created_at
   from public.chat_history
   order by created_at desc
   limit 5;
   ```

Delete the test resource only in a test project, using the resource ID from
the upload response:

```sql
delete from public.resources
where id = '<RESOURCE_UUID>'
returning id;
```

The resource-to-chunk relationship uses `ON DELETE CASCADE`. There is no
resource-delete API endpoint currently, so do not make cleanup SQL part of an
ordinary production workflow. Retain the test row instead if unsure.

## 9. Deployment readiness checklist

- **Secrets:** database URI, Gemini key, and JWT secret exist only in the
  backend environment/secret manager. They are absent from Git and logs.
- **Database:** `alembic current` is at head; pgvector extension, vector
  dimension, and HNSW index are verified.
- **Network/SSL:** deployment can reach the chosen Supabase host and requires
  TLS (`sslmode=require`).
- **CORS:** `CORS_ORIGINS` names only approved browser origins. Do not use
  `*`; CORS is not authentication.
- **Authentication:** both admin and student login succeed; upload is denied
  to students; chat requires a valid JWT.
- **Logging/errors:** inspect hosting logs for unexpected failures. The
  application logs retrieval scores only at DEBUG and avoids logging
  questions, chunk content, vectors, or secrets. Do not enable SQL parameter
  logging in production.
- **Health:** `/health` returns 200 after DB access and 503 when DB access is
  unavailable; it does not expose database details.
- **API docs:** `/docs` and `/openapi.json` are reachable. If production
  policy requires private docs, restrict them at the hosting proxy.
- **Backups/limits:** configure Supabase backups and monitor database, storage,
  and Gemini usage before inviting real users.

## Current verification status

Backend configuration, CORS restrictions, the health endpoint, migration
history, and PostgreSQL query generation can be tested locally. A live
Supabase migration and Gemini-backed upload/chat smoke test remain pending
until the project owner configures private credentials and executes the
steps above.
