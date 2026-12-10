# FinDoc Intelligence

Research a company from **its own documents** and **the news**. Upload an IPO prospectus (S-1/F-1), annual reports, 10-Ks or anything else you have, then ask questions. Every answer cites the exact passages it relies on, and a sentiment panel tracks recent news coverage.

- **Bring your own documents.** Upload PDF, HTML or text files of up to 100 MB each, such as 300-page S-1s. They are parsed, split by filing section (Risk Factors, Use of Proceeds, MD&A…), embedded and indexed in the background, with live progress in the UI.
- **Grounded answers.** A Planner → Executor → Critic agent looks up passages, compares companies and does arithmetic. The critic then checks every number against the sources before an answer goes out. Citations are clickable `[S1]` chips that open the passage, with its page and section.
- **News sentiment.** Finnhub company news (when the company has a ticker and a key is set), otherwise Google News or GDELT (no key needed). Each headline is scored by the configured LLM, with a keyword fallback. The aggregate is recency-weighted and shown alongside daily sentiment, key themes and the articles themselves.
- **Research, not advice.** "Should I invest in X?" gets a balanced bull/bear brief that draws on the filings and the news, plus a disclaimer. Personal allocation requests ("put my savings in…") and price predictions are declined.
- **The right model for each step, with automatic failover.** There's no model picker. Planning, news scoring and summaries go to a fast model; calculations and answers go to a stronger one. If a model is rate limited, retired or down, the next model in that step's chain takes over, and a rate-limited model sits out a cooldown. Each answer shows which model wrote it. Providers: Groq, Gemini, OpenAI and Anthropic via LiteLLM (each used only when its key is set), plus opt-in Ollama for local use.

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19 + Vite, served by Nginx in Docker |
| API | FastAPI, SQLAlchemy (async), Alembic |
| Storage | PostgreSQL 16 + **pgvector** (HNSW cosine index) + Postgres full-text search (GIN) |
| Retrieval | Hybrid: dense (pgvector) + keyword (tsvector), fused with Reciprocal Rank Fusion, scoped per company |
| Agent | LangGraph: RefusalGuard → Planner → Executor → Critic (repair loop) → memory |
| LLMs | LiteLLM alias registry: Groq, Gemini, OpenAI, Anthropic, Ollama |
| Embeddings | `all-MiniLM-L6-v2` locally by default, or any LiteLLM embedding model |
| News | Finnhub (with a key), then Google News RSS and GDELT (no key) |

## Quick start (Docker)

```bash
cp .env.example backend/.env
```

Edit `backend/.env` and set at least one of `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. `FINNHUB_API_KEY` is optional: without it, news comes from Google News and GDELT. Compose reads this same file and swaps in its own `DATABASE_URL`. Then start everything:

```bash
docker compose up --build
```

- UI: http://localhost:8080
- API docs: http://localhost:8000/docs

Postgres is exposed on host port **5433**. Migrations run automatically when the backend starts.

## Local development

You need Python 3.11+, Node 20+, and Postgres with pgvector. The simplest way to get Postgres is the compose service:

```bash
docker compose up -d db
```

Backend:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp ../.env.example .env        # DATABASE_URL already points at the compose db on :5433; add an LLM key
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev                    # http://localhost:5173 (set VITE_API_URL if the API isn't on :8000)
```

### Local LLM (optional)

```bash
ollama pull llama3.1:8b
```

Then set `ENABLE_OLLAMA=true` in `backend/.env`. The `local` alias in `LLM_MODELS` points at `ollama/llama3.1:8b`; change it to use another model. Enabled local models are used after the API models; put `local` first in `FAST_MODELS` / `SMART_MODELS` to prefer it. In Docker, also set `OLLAMA_BASE_URL=http://host.docker.internal:11434`.

For a hosted deployment, use API models. Most hosts can't run a useful local model.

## Configuration

Everything is set by environment variables; see [.env.example](.env.example). The main ones:

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | none (required) | Postgres with pgvector |
| `GROQ_API_KEY` / `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | none | Each enables that provider's models |
| `LLM_MODELS` | gpt-oss, qwen (Groq), gemini, gpt, claude, local | `alias=litellm/model` pairs |
| `FAST_MODELS` | `qwen,gemini,gpt-oss` | Fallback chain for planning, news scoring/summaries, memory |
| `SMART_MODELS` | `gpt-oss,gemini,qwen` | Fallback chain for calculations, answers, research briefs |
| `ENABLE_OLLAMA` | `false` | Enables `ollama/...` models |
| `FINNHUB_API_KEY` | none | Better company news for tickers; Google News / GDELT are used without it |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | `local/all-MiniLM-L6-v2` / 384 | The dimension is fixed by the migration |
| `MAX_UPLOAD_MB` | 100 | Upload size limit |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated |

## How it works

```
upload ─► parse (PDF/HTML/text) ─► section-aware chunks ─► embed ─► Postgres (pgvector + tsvector)

question ─► RefusalGuard ─► Planner ─► Executor ─► Critic ─┬─► answer + citations
              │ (advice /    (tools:     (retrieve,   (numbers  │
              │  prediction   LOOKUP,     calculate,   & cites  └─► repair (max 2)
              │  → decline;   COMPARE,    draft)       checked)
              │  research →   CALCULATE,
              │  bull/bear)   NEWS_SENTIMENT)
```

- **Ingestion** runs as a background task. Document status moves through `queued` → `processing` (with progress) → `ready` or `failed`. A duplicate upload of the same file for the same company is rejected. Uploaded file bytes are not kept: only the extracted text chunks are stored.
- **Retrieval** only searches the selected company's `ready` documents. Dense and keyword results are merged with Reciprocal Rank Fusion.
- **CALCULATE** asks the model for an arithmetic expression over figures in the retrieved passages and evaluates it with a safe AST evaluator. Nothing from a document is ever passed to `eval`.
- **The Critic** checks that every number in the answer appears in a source (allowing for units and rounding) and that every citation exists. It sends the answer back for repair at most twice.
- **Memory**: each company has its own conversation session. Every few turns the earlier conversation is summarized so follow-up questions keep their context.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | DB, pgvector, available models, news source |
| `GET` | `/models` | Configured models, availability, and each task's fallback chain |
| `GET` / `POST` | `/companies` | List or create companies |
| `GET` / `DELETE` | `/companies/{id}` | Fetch or delete a company (and all its data) |
| `GET` / `POST` | `/companies/{id}/documents` | List documents, or upload one (multipart: `file`, `doc_type`, `title`) |
| `GET` / `DELETE` | `/documents/{id}` | Status and progress, or delete |
| `GET` | `/companies/{id}/sentiment` | Stored news, scores and aggregate |
| `POST` | `/companies/{id}/news/refresh` | Fetch and score new articles |
| `POST` | `/query` | `{session_id, company_id, query_text, model?}`; `model` only forces an alias first, for debugging |
| `GET` | `/history`, `/logs` | Session history and pipeline logs |

## Tests

Backend tests are hermetic: they use SQLite, a fake embedder and fake LLMs, and need no keys or network.

```bash
cd backend && pytest
```

Frontend (Vitest):

```bash
cd frontend && npm test
```

## Project structure

```
backend/
  app/
    main.py                 FastAPI app and endpoints
    config.py               settings, model registry
    models.py, crud.py      SQLAlchemy models and data access
    ml/                     document_processor, embeddings, hybrid_retrieval, llm_router
    services/               ingestion (background), news (fetch, score, aggregate)
    agent/                  pipeline (guard/planner/executor/critic), tools, memory, prompts
  alembic/                  migrations (pgvector + full-text indexes)
  tests/                    unit + integration
frontend/
  src/
    App.jsx                 company workspace: Ask / Documents / News tabs
    components/             CompanySidebar, DocumentsPanel, SentimentPanel, QueryInput, AnswerText, CitationList, AgentTrace, SessionContext
    hooks/                  useCompanies, useDocuments, useSentiment, useModels, useQuery, useSession
    services/api.js         API client
docker-compose.yml          pgvector Postgres + backend + frontend
```

## Limitations

- Single user for now. Companies carry an `owner_id` so authentication can be added without a schema rewrite.
- Ingestion runs inside the API process. Run one worker, or move ingestion to a job queue before scaling out.
- Scanned (image-only) PDFs have no text layer, and OCR isn't included.
- Sentiment is an automated reading of headlines, not investment advice.
