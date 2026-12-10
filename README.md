# FinDoc Intelligence

**An AI research assistant for public companies that answers questions from the company's own filings and shows exactly where every answer came from.**

Upload a company's IPO prospectus, annual report or 10-K, then ask questions in plain English: *"How fast is revenue growing?"*, *"What are the biggest risks?"*, *"What's the bull and bear case?"*. Every answer cites the exact passages it relies on, every figure is checked against those passages before the answer is shown, and recent news coverage is scored for sentiment alongside it.

[![CI](https://github.com/shailensd/financial-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/shailensd/financial-qa/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

![Research workspace: a question about Google's revenue growth and profitability, answered from its S-1 with cited sources](docs/screenshots/research.png)

<sub>The screenshots in this README show Google's 2004 IPO prospectus (S-1, 262 pages) uploaded into the app. The answers are real outputs, not mock-ups.</sub>

---

## In 30 seconds

- **What it is:** A full-stack web app: React frontend, Python/FastAPI backend, PostgreSQL with vector search, and an LLM agent that plans, retrieves, calculates and fact-checks.
- **The problem:** Financial filings are long (an S-1 is often 200–300 pages), and general-purpose chatbots answer from memory, invent figures and rarely say where a number came from. In finance, an answer you can't verify is worthless.
- **The approach:** Retrieval-augmented generation (RAG) restricted to *your* documents, plus an agent that does arithmetic with code rather than in the model's head, and a "critic" step that rejects any figure it can't find in a source.
- **Highlights:** Hybrid search (vector + keyword) · multi-step agent with a self-correction loop · per-step model routing with automatic failover across 4 LLM providers · news sentiment · live stock price · sign-in with per-user data isolation · 246 backend and 116 frontend tests in CI
- **Status:** Runs locally with Docker on free API tiers (Groq, Gemini, Finnhub, Clerk). Not hosted publicly, to keep it free.

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Engineering decisions](#engineering-decisions)
- [Quality, testing and security](#quality-testing-and-security)
- [Tech stack](#tech-stack)
- [Run it yourself](#run-it-yourself)
- [Configuration and API reference](#configuration-and-api-reference)
- [Project structure](#project-structure)
- [Limitations and next steps](#limitations-and-next-steps)

---

## What it does

### 1. Answers grounded in the filings, with sources you can open

Ask a question and the answer arrives with numbered source chips (`S1`, `S2`, …). Clicking one opens the exact passage it came from, with the document, page and filing section. The green bar is the **grounding score**: how well the answer's claims are supported by the sources.

![An answer with its cited source opened: Amendment No. 9 to Form S-1, page 54, Selected Consolidated Financial Data](docs/screenshots/citations.png)

### 2. "How it was answered": the agent's work, made visible

Every answer has an inspectable trace: the plan the agent made (which searches, which calculations), which AI model handled each step, whether the fact-check approved the answer, and how many times it had to revise itself. Nothing is a black box.

![The answer trace: models used per step, fact check approved, zero revisions, and the planner's three steps (LOOKUP, CALCULATE, LOOKUP)](docs/screenshots/agent-trace.png)

### 3. Research briefs, not investment advice

Ask "should I invest?" and you get a structured, balanced **research brief** that draws on both the filings and recent news: summary, what the documents show, key risks, news sentiment, bull case, bear case and open questions. Each claim is cited. In this example the fact-checker caught a problem in the first draft and the agent fixed it ("Self-corrected ×1").

![A research brief on Google: summary, financials, key risks, news sentiment and a bull case, all with citations](docs/screenshots/research-brief.png)

Requests for *personal* financial advice, or price predictions, are declined before any model is called, and the user is pointed to what the tool *can* do:

![A declined question: "Should I put all my savings into Google stock?"](docs/screenshots/refusal.png)

### 4. Bring your own documents

Drop in PDFs, HTML or text files of up to 100 MB. Each one is parsed, split along the filing's own sections (Risk Factors, Use of Proceeds, MD&A…), embedded and indexed in the background, with live progress. Here, a 262-page prospectus became 411 searchable passages.

![The Documents tab: upload area and a library table showing the S-1 as Ready, 262 pages, 411 passages](docs/screenshots/documents.png)

### 5. News sentiment

The app pulls recent coverage of the company and has an LLM score each article for its likely impact on the company. It then shows a recency-weighted overall score, the positive/neutral/negative mix, a daily trend and an AI summary of the key themes. The articles are listed with their individual scores, so the aggregate can be checked too.

![News & sentiment: overall score +0.08 (neutral), 25 articles (7 positive, 16 neutral, 2 negative), key themes and the article list](docs/screenshots/news.png)

### 6. Saved answers

Useful answers can be saved with their sources and reopened later. They're stored as complete snapshots, so they still work even if the original document is later deleted.

![A saved answer about Google's biggest risk factors, opened in a dialog](docs/screenshots/saved-answer.png)

### 7. Sign-in and private workspaces

Sign-in is handled by Clerk (email, Google, X). Each user only ever sees their own companies, documents, saved answers and conversation history. The backend enforces this on every request, not just the UI.

![The sign-in page](docs/screenshots/sign-in.png)

### 8. Built like a real product

Light and dark themes, a mobile layout, keyboard navigation, loading and error states, confirmation before anything destructive, and the live stock price (from Finnhub) in the company header.

<table>
  <tr>
    <td width="72%"><img src="docs/screenshots/dark.png" alt="The research workspace in dark mode"></td>
    <td width="28%"><img src="docs/screenshots/mobile.png" alt="The company workspace on a phone"></td>
  </tr>
  <tr>
    <td align="center"><sub>Dark mode</sub></td>
    <td align="center"><sub>Phone layout</sub></td>
  </tr>
</table>

---

## How it works

### Architecture

```mermaid
flowchart LR
    U([User]) --> FE["React frontend<br/>(Vite, Nginx)"]
    FE -- "HTTPS + Clerk session token" --> API["FastAPI backend"]
    FE -. sign-in .-> CL["Clerk"]
    API -. verifies token .-> CL
    API --> DB[("PostgreSQL<br/>pgvector + full-text search")]
    API --> AG["LangGraph agent"]
    AG --> DB
    AG --> LLM["LLM router (LiteLLM)<br/>Groq · Gemini · OpenAI · Anthropic"]
    API --> ING["Background ingestion<br/>parse → chunk → embed"]
    ING --> DB
    API --> NEWS["News: Finnhub,<br/>Google News, GDELT"]
    API --> PX["Stock price: Finnhub"]
```

### What happens when you upload a document

1. **Parse.** Text is extracted page by page from the PDF, HTML or text file, keeping page numbers for citations.
2. **Chunk by section.** The text is split into overlapping passages that follow the filing's own headings, so each passage knows whether it's from "Risk Factors" or "Use of Proceeds".
3. **Embed and index.** Each passage gets a vector embedding (stored with pgvector, HNSW index) *and* a full-text index (Postgres `tsvector`).
4. Progress is reported live (`queued → processing → ready`). Duplicate uploads are rejected, and the original file isn't kept: only the extracted text.

### What happens when you ask a question

```mermaid
flowchart LR
    Q([Question]) --> G{"Guard"}
    G -- "personal advice /<br/>price prediction" --> D([Polite decline])
    G -- "research question" --> P["Planner<br/>chooses tools"]
    P --> E["Executor<br/>runs tools, drafts answer"]
    E --> C{"Critic<br/>fact-check"}
    C -- "every figure and citation<br/>found in a source" --> A([Answer + citations])
    C -- "problem found<br/>(max 2 times)" --> E
```

- **Guard:** catches requests for personal allocation advice ("put my savings in…") and price predictions, and turns "should I invest?" into a balanced research brief instead.
- **Planner:** breaks the question into steps using four tools:
  - `LOOKUP`: search this company's documents.
  - `COMPARE`: the same search across two companies or periods.
  - `CALCULATE`: arithmetic on figures from the passages.
  - `NEWS_SENTIMENT`: the scored news coverage.
- **Retrieval is hybrid:** vector search finds passages that *mean* the same thing, and keyword search finds exact terms such as "AdSense" or "Class B". The two result lists are merged with Reciprocal Rank Fusion. Only the selected company's documents are searched.
- **Executor:** runs the plan and drafts an answer using only the retrieved passages, citing each claim.
- **Critic:** checks that every number in the draft appears in a source (allowing for units and rounding, e.g. "$1.47 billion" vs "1,465,934 thousand") and that every citation exists. If not, the draft goes back for repair, at most twice.
- **Memory:** each company has its own conversation. Older turns are summarized so follow-up questions keep their context.

### Picking the right model for each step

There's no model dropdown. Each step is routed to a tier:
- **Fast:** planning, news scoring and summaries.
- **Smart:** calculations and writing answers.

Each tier is a fallback chain across providers. If a model is rate-limited, retired or down, the next one takes over automatically, and a rate-limited model sits out a cooldown. On free API tiers this is what keeps the app working when one provider throttles. The trace shows which model actually handled each step.

---

## Engineering decisions

A few choices worth calling out, and why:

| Decision | Why |
|---|---|
| **Arithmetic runs in code, not in the LLM** | Language models are unreliable at maths. `CALCULATE` has the model write an expression over figures from the passages, then evaluates it with a small, safe AST evaluator. Nothing from a document is ever passed to `eval`. |
| **A critic that checks figures against sources** | The most damaging failure in a financial tool is a confident, made-up number. The critic makes "no source, no number" a hard rule rather than a prompt instruction. |
| **Hybrid search instead of vectors alone** | Filings are full of exact terms (tickers, share classes, product names) that embeddings blur. Keyword search catches them; vectors catch paraphrases. Rank fusion gets the best of both without tuning weights. |
| **Section-aware chunking** | Passages that follow the filing's structure retrieve better, and the source shows *where* in the filing a fact came from. |
| **Postgres + pgvector, not a separate vector database** | One database holds documents, vectors, full-text indexes, users' data and history. That means fewer moving parts, real transactions, and simple per-user scoping with SQL. |
| **Per-step model routing with failover** | Cheap, fast models where speed matters; stronger ones where accuracy does; and resilience to free-tier rate limits. |
| **Saved answers stored as full snapshots** | A saved answer stays readable and verifiable even after the underlying document or query rows are deleted. |
| **Auth enforced in the API, not just the UI** | Every data endpoint checks the Clerk token and filters by owner. Another user's data returns 404, not 403, so ids don't leak. Even the agent's `COMPARE` tool can only see the user's own companies. |
| **The frontend fetches its auth config at runtime** | The Clerk key lives in one place (the backend's environment), so turning sign-in on needs no frontend rebuild. |

---

## Quality, testing and security

- **362 automated tests** (246 backend, 116 frontend), run in **GitHub Actions** on every pull request. `main` is protected: changes go in through pull requests with passing checks.
- **Backend tests are hermetic.** They use SQLite, a fake embedder and scripted fake LLMs, so they need no API keys, network or GPU, and run in a few seconds. They cover:
  - Parsing and chunking.
  - Retrieval.
  - Every agent step: guard, planner, critic, repair loop and memory.
  - Model failover.
  - News scoring.
  - The API end to end.
- **Authentication tests:**
  - Tokens are signed locally with test keys.
  - They cover expired, forged, wrong-issuer and wrong-origin tokens.
  - They prove two users can't see or modify each other's data through any endpoint.
- **Frontend:** Vitest and Testing Library tests cover the components, hooks and API client. ESLint runs in CI.
- **Security practices:**
  - Secrets are only read from environment files that are never committed.
  - Uploads are size-limited and type-checked.
  - Document text is never executed.
  - Errors return clean messages without stack traces.

---

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, plain CSS with a small token-based design system (light/dark), served by Nginx |
| Backend | Python 3.12, FastAPI, SQLAlchemy (async), Alembic migrations |
| Database | PostgreSQL 16 with **pgvector** (HNSW index) and full-text search (GIN) |
| AI / agent | LangGraph agent; LiteLLM routing across Groq, Google Gemini, OpenAI and Anthropic (plus optional local Ollama) |
| Embeddings | `all-MiniLM-L6-v2` (sentence-transformers) running locally on CPU |
| Data sources | Finnhub (company news and stock quotes), Google News RSS and GDELT (news fallback, no key needed) |
| Auth | Clerk (`@clerk/react`); the backend verifies session tokens with PyJWT against Clerk's public keys |
| Testing / CI | pytest, Vitest and Testing Library, ESLint, GitHub Actions |
| Packaging | Docker Compose (Postgres, backend, frontend) |

---

## Run it yourself

Everything runs locally with Docker. All the external services have free tiers.

**1. Get free API keys**
- **LLM (at least one):** [Groq](https://console.groq.com) and/or [Google AI Studio](https://aistudio.google.com) (Gemini).
- **Optional, for news and stock prices:** [Finnhub](https://finnhub.io). Without it, news comes from Google News and GDELT and no price is shown.
- **Optional, for sign-in:** [Clerk](https://clerk.com). Without it, the app runs as a single user with no login.

**2. Configure and start**

```bash
cp .env.example backend/.env    # then add your keys to backend/.env
docker compose up --build
```

- App: http://localhost:8080
- API docs (interactive): http://localhost:8000/docs

Migrations run automatically when the backend starts. Postgres is exposed on host port **5433**.

**3. Try it:** create a company with a ticker (e.g. *Google, GOOG*), upload a filing (an S-1 or 10-K PDF from [SEC EDGAR](https://www.sec.gov/edgar/search/)), wait for it to show **Ready**, and ask a question.

<details>
<summary><b>Local development without Docker</b></summary>

You need Python 3.11+, Node 20+ and Postgres with pgvector. The simplest way to get Postgres is the compose service:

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

Tests:

```bash
cd backend && pytest
cd frontend && npm test
```

</details>

<details>
<summary><b>Using a local LLM (Ollama)</b></summary>

```bash
ollama pull llama3.1:8b
```

Then set `ENABLE_OLLAMA=true` in `backend/.env`. The `local` alias in `LLM_MODELS` points at `ollama/llama3.1:8b`; change it to use another model. Enabled local models are used after the API models; put `local` first in `FAST_MODELS` / `SMART_MODELS` to prefer it. In Docker, also set `OLLAMA_BASE_URL=http://host.docker.internal:11434`.

</details>

<details>
<summary><b>Turning on sign-in (Clerk)</b></summary>

1. Create an application at [clerk.com](https://clerk.com) and choose the sign-in methods you want (email, Google, ...).
2. Copy its **publishable** key (Dashboard → API Keys, `pk_test_...`) into `backend/.env` as `CLERK_PUBLISHABLE_KEY` (`VITE_CLERK_PUBLISHABLE_KEY`, the name in Clerk's Vite guide, works too). The secret key isn't needed.
3. Restart the backend (`docker compose up -d --build backend`). The frontend reads the key from `GET /auth/config` at startup, so it needs no rebuild.

The frontend sends the Clerk session token with every request as `Authorization: Bearer <token>`. The API checks its signature against the Clerk instance's public keys, as well as its expiry, issuer and origin (`azp`), and uses the Clerk user id as the owner of everything that user creates. Conversation sessions are namespaced per user. `/`, `/health`, `/models` and `/auth/config` stay public.

**Existing data.** Data created before sign-in was turned on has no owner, so signed-in users don't see it. To hand it to one account, copy the user id (`user_...`) from the Clerk dashboard and run:

```bash
docker compose exec db psql -U findoc -d findoc -c "UPDATE companies SET owner_id = 'user_...' WHERE owner_id IS NULL; UPDATE saved_answers SET owner_id = 'user_...' WHERE owner_id IS NULL;"
```

For production, use a Clerk production instance (`pk_live_...`) and set `CORS_ORIGINS` (or `CLERK_AUTHORIZED_PARTIES`) to your site's origin.

</details>

---

## Configuration and API reference

<details>
<summary><b>Environment variables</b></summary>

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

</details>

<details>
<summary><b>REST API</b></summary>

Interactive docs are served at `/docs`. With sign-in on, every endpoint except `/`, `/health`, `/models` and `/auth/config` needs `Authorization: Bearer <Clerk session token>`.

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

</details>

<details>
<summary><b>More implementation details</b></summary>

- **Ingestion** runs as a background task inside the API process. Document status moves through `queued` → `processing` (with progress) → `ready` or `failed`. A duplicate upload of the same file for the same company is rejected. Uploaded file bytes are not kept: only the extracted text chunks are stored.
- **Retrieval** only searches the selected company's `ready` documents. Dense and keyword results are merged with Reciprocal Rank Fusion.
- **News** comes from Finnhub company news when the company has a ticker and a key is set, otherwise Google News or GDELT. Each headline is scored by the configured LLM, with a keyword fallback. The aggregate is recency-weighted (7-day half-life).
- **Saved answers** store the answer, the cited passage text, the trace and the models used. They don't depend on the original query, citation or chunk rows, which are removed when a document is deleted. Deleting a company deletes its saved answers.
- **Stock prices** come from Finnhub's free `/quote` endpoint: the latest US trade, typically from one exchange rather than the consolidated tape, fetched on request (not streamed). Each symbol is cached for about 30 seconds to stay under the free limit of 60 requests a minute. Nothing is stored.

</details>

---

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
docs/screenshots/           images used in this README
docker-compose.yml          pgvector Postgres + backend + frontend
```

---

## Limitations and next steps

**Known limitations**
- Document processing runs inside the API process, so the backend runs as a single worker. Scaling out would mean moving ingestion to a job queue (e.g. Celery or Arq with Redis).
- Scanned, image-only PDFs have no text layer, and OCR isn't included.
- Free-plan stock prices cover US tickers and come from a single exchange, so they're for context, not trading.
- Sentiment is an automated reading of headlines, not investment advice.
- Data is private per user, with no sharing or teams yet.

**Ideas for next steps**
- A job queue for ingestion, so uploads survive restarts and the API can scale horizontally.
- OCR for scanned filings, and table extraction for financial statements.
- Fetching filings directly from SEC EDGAR by ticker, instead of uploading them.
- Shared team workspaces (Clerk organizations).
- An evaluation set of question–answer pairs to measure answer accuracy and grounding over time.

---

<sub>FinDoc Intelligence is a research tool. Nothing it produces is investment advice.</sub>
