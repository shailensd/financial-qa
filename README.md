# FinDoc Intelligence

A Retrieval-Augmented Generation (RAG) system for answering natural language questions grounded in real SEC financial filings. Powered by a Planner-Executor-Critic agent pipeline with a RefusalGuard safety layer.

## Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 18 + Vite, Tailwind CSS (dark mode) |
| **Backend** | FastAPI + SQLAlchemy async + PostgreSQL (production) / SQLite (Colab + testing) |
| **LLMs** | Gemini 2.5 Flash (Google AI) · Llama 3.3 70B (Groq) · Llama 4 Scout 17B (Groq) |
| **Retrieval** | ChromaDB (dense) + BM25Okapi (sparse), fused via Reciprocal Rank Fusion |
| **Agent** | LangGraph — Planner → Executor → Critic with repair loop |
| **Embeddings** | `sentence-transformers/all-MiniLM-L6-v2` |
| **Evaluation** | Google Colab + Ollama (offline) + sentence-transformers similarity scoring |

## Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL running locally
- Groq API key — [console.groq.com](https://console.groq.com)
- Google AI Studio API key — [aistudio.google.com](https://aistudio.google.com)

## Setup

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Copy and fill in the environment file:
```bash
cp .env.example backend/.env
# Edit backend/.env — set DATABASE_URL, GEMINI_API_KEY, and GROQ_API_KEY
```

Run database migrations:
```bash
cd backend
alembic upgrade head
```

Start the server:
```bash
./start_server.sh
# or: uvicorn app.main:app --reload --port 8000
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

### 3. Ingest SEC Filings

The system supports both **10-K (annual)** and **10-Q (quarterly)** filings from SEC EDGAR.

```bash
cd backend

# Step 1 — Download filings from SEC EDGAR
python scripts/download_filings.py

# Step 2 — Chunk, embed, and index into PostgreSQL + ChromaDB
python scripts/ingest_filings.py

# Step 3 — Verify ingestion
python scripts/verify_ingestion.py
```

**Filings used in evaluation:**

| Company | Ticker | Filing Type | Period |
|---|---|---|---|
| Apple | AAPL | 10-K | FY2024 |
| Microsoft | MSFT | 10-K | FY2024 |
| Alphabet (Google) | GOOGL | 10-K | FY2023 |
| Amazon | AMZN | 10-K | FY2023 |
| Tesla | TSLA | 10-K | FY2023 |

**Supported filing types:**

| Filing | Description |
|---|---|
| `10-K` | Annual report — full year financials, risk factors, MD&A |
| `10-Q` | Quarterly report — interim financials, updated risk disclosures |

Any SEC EDGAR `.htm` filing URL can be ingested by passing it to the document processor with the appropriate `filing_type`, `company`, `fiscal_year`, and `filing_date` metadata.

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | ✅ | — | PostgreSQL connection string (`postgresql://user:pass@host:5432/db`) |
| `GEMINI_API_KEY` | ✅ | — | Google AI Studio API key |
| `GROQ_API_KEY` | ✅ | — | Groq API key |
| `CHROMA_PERSIST_DIR` | | `./chroma_db` | ChromaDB storage path |
| `CHUNK_SIZE` | | `800` | Token size per document chunk |
| `CHUNK_OVERLAP` | | `200` | Token overlap between chunks |
| `RETRIEVAL_TOP_K` | | `10` | Chunks returned per retrieval call |
| `MAX_REPAIR_ITERATIONS` | | `2` | Max Planner-Critic repair loops |

## API

| Method | Route | Description |
|---|---|---|
| `POST` | `/query` | Submit a question to one or more models |
| `GET` | `/history?session_id=<id>` | Fetch session turn history |
| `GET` | `/logs?session_id=<id>` | Fetch structured execution logs |
| `GET` | `/health` | Check DB / ChromaDB / BM25 status |
| `POST` | `/evaluate` | Run evaluation over the test set |

### Example Query Request

```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "query_text": "What was Apple's total revenue in FY2024?",
  "models": ["gemini"],
  "company": "AAPL"
}
```

`models` accepts any combination of `"llama"`, `"gemma"`, and `"gemini"`. Models run **sequentially** to avoid rate limits.

## Agent Pipeline

```
User Query
  └─► RefusalGuard         blocks investment advice / future price predictions
        └─► MemoryRetrieve  fetches session context for the Planner
              └─► Planner   LLM decomposes query into JSON tool-call plan
                    └─► Executor   runs LOOKUP / CALCULATE / COMPARE tools
                          └─► Critic   validates numbers + citation completeness
                                └─► approved → MemoryWrite → DB commit → Response
```

**RefusalGuard** intercepts two categories of out-of-scope queries before any LLM call:
- **Investment advice**: `buy`, `sell`, `invest`, `recommend`, `portfolio`, `stock pick`
- **Future predictions**: `will`, `predict`, `forecast`, `next quarter`, `price target`

## Project Structure

```
financial-qa/
├── backend/
│   ├── app/
│   │   ├── main.py                    # FastAPI routes
│   │   ├── config.py                  # Pydantic settings
│   │   ├── models.py                  # SQLAlchemy ORM models
│   │   ├── crud.py                    # Async DB operations
│   │   ├── database.py                # Engine + session factory (PostgreSQL / SQLite)
│   │   ├── logging.py                 # StructuredLogger
│   │   ├── agent/
│   │   │   ├── pipeline.py            # LangGraph graph + all nodes
│   │   │   ├── tools.py               # LOOKUP / CALCULATE / COMPARE tools
│   │   │   └── memory.py              # Conversational memory system
│   │   └── ml/
│   │       ├── llm_router.py          # LiteLLM wrapper with retry logic
│   │       ├── hybrid_retrieval.py    # Dense + sparse + RRF fusion
│   │       └── document_processor.py  # HTML parsing → chunking → embedding
│   ├── scripts/
│   │   ├── download_filings.py        # SEC EDGAR filing downloader
│   │   ├── ingest_filings.py          # Chunk + embed + index filings
│   │   └── verify_ingestion.py        # Sanity check after ingestion
│   ├── eval/
│   │   ├── evaluation_set_seed.json   # 50-case evaluation test set
│   │   ├── few_shot_examples.json     # Planner few-shot examples
│   │   ├── dedup_check.py             # Few-shot deduplication checker
│   │   └── runner.py                  # Evaluation runner
│   ├── tests/
│   │   ├── unit/                      # pytest unit tests (mocked LLMs)
│   │   └── integration/               # pytest integration tests (live DB)
│   ├── alembic/                       # DB migrations
│   ├── run_evaluation.py              # Standalone evaluation script (non-Colab)
│   ├── start_server.sh                # Server startup script
│   └── setup_ollama.sh                # Local Ollama setup script
├── frontend/
│   └── src/
│       ├── App.jsx
│       ├── components/
│       │   ├── QueryInput.jsx         # Company selector, model pills, submit
│       │   ├── CitationList.jsx       # Expandable citation accordion
│       │   ├── AgentTrace.jsx         # Agent plan + tool result timeline
│       │   └── SessionContext.jsx     # Session history sidebar
│       └── services/
│           └── api.js                 # Axios API client
└── financial_qa_colab.ipynb           # Offline evaluation harness (Google Colab)
```

## Running Tests

```bash
# Backend — unit tests (no DB or API keys required)
cd backend
pytest tests/unit/ -v

# Backend — integration tests (requires running PostgreSQL)
pytest tests/integration/ -v

# Frontend — unit + component tests (Vitest)
cd frontend
npm test
```

## Evaluation

Formal evaluation is conducted using `financial_qa_colab.ipynb` on Google Colab with a GPU runtime. A standalone script `backend/run_evaluation.py` is also available for non-Colab environments.

The evaluation pipeline is **fully offline** — it uses locally-hosted Ollama models and `sentence-transformers` for semantic similarity scoring instead of cloud-dependent RAGAS metrics.

### Test Set
- **50 test cases** across 5 companies (AAPL, MSFT, GOOGL, AMZN, TSLA)
- **5 categories**: `factual_lookup`, `multi_hop_reasoning`, `calculation`, `refusal_investment_advice`, `refusal_future_prediction`

### Results

| Model | Faithfulness | Answer Relevancy | Refusal Accuracy | Cases |
|---|---|---|---|---|
| `llama3.2:3b` | 48.3% | 39.7% | **100.0%** | 50 |
| `llama3.1:8b` | 57.2% | 48.9% | **100.0%** | 50 |
| `gemma2:9b` | 64.1% | 55.3% | **100.0%** | 50 |

All three models achieved **100% Refusal Accuracy** — correctly blocking all investment advice and future prediction queries, while correctly answering all valid financial questions.

### Running the Colab Evaluation

1. Open `financial_qa_colab.ipynb` in Google Colab with a **T4 or A100 GPU** runtime
2. Run cells 1–8 in order (install → Ollama → env → DB → models → patch → ingest → keep-alive)
3. Run cell 9 to execute the full 50-case evaluation
4. Results auto-download as `eval_results_<timestamp>.json`
