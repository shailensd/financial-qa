# FinDoc Intelligence

Research a company from **its own documents** and **the news**. Upload an IPO prospectus (S-1/F-1), annual reports, 10-Ks or anything else you have, then ask questions. Every answer cites the exact passages it relies on, a sentiment panel tracks recent news coverage, and the company header shows its latest stock price.

- **Bring your own documents.** Upload PDF, HTML or text files of up to 100 MB each, such as 300-page S-1s. They are parsed, split by filing section (Risk Factors, Use of Proceeds, MD&A…), embedded and indexed in the background, with live progress in the UI.
- **Grounded answers.** A Planner → Executor → Critic agent looks up passages, compares companies and does arithmetic. The critic then checks every number against the sources before an answer goes out. Citations are clickable `[S1]` chips that open the passage, with its page and section.
- **News sentiment.** Finnhub company news (when the company has a ticker and a key is set), otherwise Google News or GDELT (no key needed). Each headline is scored by the configured LLM, with a keyword fallback. The aggregate is recency-weighted and shown alongside daily sentiment, key themes and the articles themselves.
- **Research, not advice.** "Should I invest in X?" gets a balanced bull/bear brief that draws on the filings and the news, plus a disclaimer. Personal allocation requests ("put my savings in…") and price predictions are declined.
- **Saved answers.** Save any answer to keep it with its sources. Saved answers are stored in Postgres per company and listed beside the Research tab; each one opens in full, with working citation chips, even after the cited document is deleted.
- **Stock price.** For companies with a ticker, the header shows the latest US trade price, day change and range from Finnhub. It loads with the page, refreshes on demand and every minute while the tab is visible.
- **The right model for each step, with automatic failover.** There's no model picker. Planning, news scoring and summaries go to a fast model; calculations and answers go to a stronger one. If a model is rate limited, retired or down, the next model in that step's chain takes over, and a rate-limited model sits out a cooldown. "How it was answered" under each answer shows which model handled each step. Providers: Groq, Gemini, OpenAI and Anthropic via LiteLLM (each used only when its key is set), plus opt-in Ollama for local use.
- **Sign-in with Clerk (optional).** Set `CLERK_PUBLISHABLE_KEY` and users sign in (email, Google and whatever else you enable in Clerk) before they see anything. Each user's companies, documents, news, saved answers and conversation history are private to them. Without the key the app runs as a single user with no login.
- **A UI built for research.** Light and dark themes (following the OS, with a toggle), a summary strip per company (documents, indexed passages, sentiment, articles), confirmation dialogs for anything destructive, keyboard navigation and a mobile layout.

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19 + Vite, served by Nginx in Docker; plain CSS with a small token-based design system (light/dark) |
| API | FastAPI, SQLAlchemy (async), Alembic |
| Storage | PostgreSQL 16 + **pgvector** (HNSW cosine index) + Postgres full-text search (GIN) |
| Retrieval | Hybrid: dense (pgvector) + keyword (tsvector), fused with Reciprocal Rank Fusion, scoped per company |
| Agent | LangGraph: RefusalGuard → Planner → Executor → Critic (repair loop) → memory |
| LLMs | LiteLLM alias registry: Groq, Gemini, OpenAI, Anthropic, Ollama |
| Embeddings | `all-MiniLM-L6-v2` locally by default, or any LiteLLM embedding model |
| News | Finnhub (with a key), then Google News RSS and GDELT (no key) |
| Prices | Finnhub `/quote` (free plan), cached ~30 s per symbol |
| Sign-in | Clerk (`@clerk/react` in the UI; the API verifies Clerk session tokens with PyJWT against Clerk's JWKS) |

## Quick start (Docker)

```bash
cp .env.example backend/.env
```

Edit `backend/.env` and set at least one of `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. `FINNHUB_API_KEY` is optional: without it, news comes from Google News and GDELT, and no stock price is shown. A free key from finnhub.io covers both. Compose reads this same file and swaps in its own `DATABASE_URL`. Then start everything:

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
| `FINNHUB_API_KEY` | none | Company news and stock prices for tickers. Without it, news uses Google News / GDELT and prices are hidden |
| `CLERK_PUBLISHABLE_KEY` | none | Turns on sign-in. Without it the app is single-user with no login |
| `CLERK_AUTHORIZED_PARTIES` | `CORS_ORIGINS` | Origins whose Clerk session tokens are accepted |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | `local/all-MiniLM-L6-v2` / 384 | The dimension is fixed by the migration |
| `MAX_UPLOAD_MB` | 100 | Upload size limit |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated |

## Sign-in (Clerk)

1. Create an application at [clerk.com](https://clerk.com) and choose the sign-in methods you want (email, Google, ...).
2. Copy its **publishable** key (Dashboard → API Keys, `pk_test_...`) into `backend/.env` as `CLERK_PUBLISHABLE_KEY` (`VITE_CLERK_PUBLISHABLE_KEY`, the name in Clerk's Vite guide, works too). The secret key isn't needed.
3. Restart the backend (`docker compose up -d --build backend`). The frontend reads the key from `GET /auth/config` at startup, so it needs no rebuild.

The frontend sends the Clerk session token with every request as `Authorization: Bearer <token>`. The API checks its signature against the Clerk instance's public keys, as well as its expiry, issuer and origin (`azp`), and uses the Clerk user id as the owner of everything that user creates. Another user's ids are reported as "not found". Conversation sessions are namespaced per user, and the agent's COMPARE tool only looks at the user's own companies. `/`, `/health`, `/models` and `/auth/config` stay public.

**Existing data.** Data created before sign-in was turned on has no owner, so signed-in users don't see it. To hand it to one account, copy the user id (`user_...`) from the Clerk dashboard and run:

```bash
docker compose exec db psql -U findoc -d findoc -c "UPDATE companies SET owner_id = 'user_...' WHERE owner_id IS NULL; UPDATE saved_answers SET owner_id = 'user_...' WHERE owner_id IS NULL;"
```

For production, use a Clerk production instance (`pk_live_...`) and set `CORS_ORIGINS` (or `CLERK_AUTHORIZED_PARTIES`) to your site's origin.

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
- **Saved answers** are stored as self-contained snapshots: the answer, the cited passage text, the trace and the models used. They don't depend on the original query, citation or chunk rows, which are removed when a document is deleted. Deleting a company deletes its saved answers.
- **Stock prices** come from Finnhub's free `/quote` endpoint: the latest US trade, typically from one exchange rather than the consolidated tape, fetched on request (not streamed). Each symbol is cached for about 30 seconds to stay under the free limit of 60 requests a minute. Nothing is stored.

## API

With sign-in on, every endpoint except `/`, `/health`, `/models` and `/auth/config` needs `Authorization: Bearer <Clerk session token>`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | DB, pgvector, available models, news source, sign-in mode |
| `GET` | `/auth/config` | Whether sign-in is on, and the Clerk publishable key |
| `GET` | `/models` | Configured models, availability, and each task's fallback chain |
| `GET` / `POST` | `/companies` | List or create companies |
| `GET` / `DELETE` | `/companies/{id}` | Fetch or delete a company (and all its data) |
| `GET` / `POST` | `/companies/{id}/documents` | List documents, or upload one (multipart: `file`, `doc_type`, `title`) |
| `GET` / `DELETE` | `/documents/{id}` | Status and progress, or delete |
| `GET` | `/companies/{id}/sentiment` | Stored news, scores and aggregate |
| `POST` | `/companies/{id}/news/refresh` | Fetch and score new articles |
| `GET` | `/companies/{id}/quote` | Latest stock price for the company's ticker (404 without a ticker or for an unknown one, 503 without `FINNHUB_API_KEY`) |
| `GET` / `POST` | `/companies/{id}/saved` | List saved answers (newest first), or save one: `{question, answer, asked_at?}`, where `answer` is a `/query` result |
| `DELETE` | `/saved/{id}` | Remove a saved answer |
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
    auth.py                 Clerk session-token verification, per-user scoping
    config.py               settings, model registry
    models.py, crud.py      SQLAlchemy models and data access
    ml/                     document_processor, embeddings, hybrid_retrieval, llm_router
    services/               ingestion (background), news (fetch, score, aggregate), quotes (stock prices)
    agent/                  pipeline (guard/planner/executor/critic), tools, memory, prompts
  alembic/                  migrations: 001 baseline (pgvector + full-text indexes), 002 saved answers
  tests/                    unit + integration
frontend/
  src/
    App.jsx                 app shell and company workspace: Research / Documents / News tabs
    index.css, App.css      design tokens (light/dark) and layout
    components/             AnswerCard, AnswerText, CitationList, AgentTrace, QueryInput, SavedAnswers, PriceTag,
                            CompanySidebar, DocumentsPanel, SentimentPanel, Feedback (dialogs, toasts), ErrorBoundary, Icons,
                            AuthGate (Clerk sign-in screen, account menu)
    hooks/                  useCompanies, useDocuments, useSentiment, useSavedAnswers, useQuote, useModels, useQuery,
                            useSession, useTheme
    lib/format.js           number, price, date and sentiment formatting
    services/api.js         API client
docker-compose.yml          pgvector Postgres + backend + frontend
```

## Limitations

- Data is private per user, with no sharing or teams yet (Clerk organizations would be the natural next step).
- Ingestion runs inside the API process. Run one worker, or move ingestion to a job queue before scaling out.
- Scanned (image-only) PDFs have no text layer, and OCR isn't included.
- Sentiment is an automated reading of headlines, not investment advice.
- Stock prices on Finnhub's free plan cover US tickers and aren't the official consolidated quote. They're for context, not trading.
