# KnowledgeFlow

ChatGPT-style AI assistant backed by a **single curated document library**. Documents live in `content/` and are ingested by the system (not uploaded by end users). Users chat and receive grounded, cited answers via RAG and a LangGraph agent.

## Demo

![KnowledgeFlow demo: grounded answer with live agent steps and a cited source, a follow-up that uses chat history, a low-confidence reply to an out-of-scope question, and a blocked prompt-injection attempt](./portfolio/KnowledgeFlow-demo-2026-12-14.gif)

32-second walkthrough of the live app ([MP4](./portfolio/KnowledgeFlow-demo-2026-12-14.mp4)):

1. A question answered from the library, with live agent steps, a confidence badge and a cited source.
2. Opening the citation to see the exact excerpt.
3. A follow-up ("How would *that* be different…") answered using the conversation history.
4. An out-of-scope question ("current price of Bitcoin") answered honestly with low confidence and no sources.
5. A prompt-injection attempt blocked by the input guardrail.

Live: [knowledge-flow-nine.vercel.app](https://knowledge-flow-nine.vercel.app) (sign-in required; the free API may take up to a minute to wake).

## Stack

| Layer | Tech |
|-------|------|
| Frontend | Next.js 16, React, Tailwind, Clerk |
| Backend | FastAPI, LangGraph, LangChain |
| Data | PostgreSQL + pgvector, Redis |
| Observability | Langfuse |
| Eval | RAGAS + LLM faithfulness judge |
| Deploy | Vercel (frontend), Render (API) |

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Next.js (Vercel)  —  ChatGPT UI + Clerk auth           │
└──────────────────────────┬──────────────────────────────┘
                           │ HTTPS / SSE
┌──────────────────────────▼──────────────────────────────┐
│  FastAPI  —  LangGraph agent, RAG, guardrails, Langfuse │
└───────┬─────────────────┬───────────────────────────────┘
        │                 │
   PostgreSQL          Redis
   + pgvector          (sessions)
        ▲
   content/ → python -m app.ingest
```

## Prerequisites

- Node.js 20+
- Python 3.11+
- Docker & Docker Compose

## Quick start

### 1. Infrastructure

```bash
docker compose up -d
```

Postgres (with pgvector) on `localhost:5433`, Redis on `localhost:6379`.

### 2. Environment

```bash
cp .env.example .env
# Edit .env — Clerk, DashScope/Qwen keys, Langfuse (optional)

ln -sf ../.env frontend/.env.local
```

### 3. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

Health: http://localhost:8000/health

### 4. Frontend

```bash
cd frontend
npm install && npm run dev
```

App: http://localhost:3000

## Content library & ingest

Add PDF, DOCX, TXT, or Markdown files to [`content/`](./content/), then:

```bash
cd backend && source .venv/bin/activate
python -m app.ingest              # ingest all files
python -m app.ingest --changed-only  # skip unchanged (content hash)
```

List documents: `GET /api/v1/documents`

## MCP server

Any [MCP](https://modelcontextprotocol.io) client, such as Claude Desktop, can search the library through a read-only local server ([`backend/app/mcp_server.py`](./backend/app/mcp_server.py)):

| Tool | Returns |
|------|---------|
| `search_library(query, limit=3)` | Matching excerpts, best first, with source filename and similarity score |
| `list_documents()` | Documents available to search |

```bash
cd backend && pip install -e ".[mcp]"
```

Add it to the client's MCP config, with Postgres running and the documents ingested:

```json
{
  "mcpServers": {
    "knowledgeflow": {
      "command": "/path/to/KnowledgeFlow/backend/.venv/bin/python",
      "args": ["-m", "app.mcp_server"]
    }
  }
}
```

To try it without an MCP app, [`examples/mcp_demo.py`](./backend/examples/mcp_demo.py) is a minimal client in which a model picks the tools and answers from the results ([68-second video](./portfolio/KnowledgeFlow-mcp-demo-2026-12-17.mp4), real output with the waiting time shortened):

```bash
cd backend && python examples/mcp_demo.py "How long until my money doubles at 6% a year?"
```

It uses the stdio transport: the client starts it as a local process, so no network endpoint is exposed. It reuses the retrieval code behind the chat, and the client's own model writes the answer.

## Evaluation

Golden Q&A pairs: [`eval/dataset.json`](./eval/dataset.json) — **40 cases** (v3) over a 30-document library: 26 single-document questions, many worded differently from the source, 5 that need two documents, 3 tricky (paraphrased or answer in a list/table), and 6 that must be refused (`"should_refuse": true`: out of scope or prompt injection).

```bash
docker compose up -d
cd backend
python -m app.ingest --changed-only
pip install -e ".[eval]"   # optional RAGAS metrics (default judge needs OPENAI_API_KEY)
python -m app.eval --output ../eval-report.json
```

Per question it reports context hit, context recall (share of expected documents retrieved), the rank of the first expected document (top-1 hit rate and mean reciprocal rank) and LLM-judge faithfulness; refusal cases are scored on whether the app declined (blocked by the input guardrail, or `low` confidence with no sources). Retrieval and faithfulness scores are averaged over answerable cases only.

**Latest run** (17 Dec 2026, [report](./eval/reports/eval-report-2026-12-17.json)):

| Metric | Score |
|---|---|
| Expected document ranked first (34 answerable) | 0.91 (31/34) |
| Mean reciprocal rank | 0.96 |
| Expected document in the top 5 | 1.00 |
| Avg context recall | 1.00 |
| Avg faithfulness | 1.00 |
| Refusal accuracy (6 refusal cases) | 1.00 (6/6) |
| False refusals | 0 |

In the three misses the right document came second, behind a close neighbour, and the answer still cited it.

Caveats: 30 single-chunk documents is still a small library. The faithfulness judge is the same model that wrote the answers and sees only the first 3,000 characters of context. The eval runs one retrieval + answer step (no planner or chat history).

## Observability

Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_BASE_URL` in `.env`. Each chat request creates a Langfuse trace with agent step spans and retrieval metadata.

[Watch a 63-second walkthrough](./portfolio/KnowledgeFlow-langfuse-demo-2026-12-17.mp4): finding out why one question went unanswered, using real traces from the live app.

## Deployment

| Service | Platform | Config |
|---------|----------|--------|
| Frontend | [Vercel](https://vercel.com) | Root directory: `frontend/`; set `NEXT_PUBLIC_API_URL` |
| API | [Render](https://render.com) | `render.yaml` + `backend/Dockerfile` |
| Postgres | Render / Supabase | Enable pgvector |
| Redis | Upstash / Render | Session memory |

Set `CORS_ORIGINS=https://your-app.vercel.app` on the API.

## Lint & test

```bash
cd backend && ruff check app tests && pytest
cd frontend && npm run lint && npm run build
```

## Project status

All milestones **M0–M6** complete.

## Repository layout

```
KnowledgeFlow/
├── content/          # Curated source documents
├── eval/             # Golden Q&A eval dataset
├── frontend/         # Next.js app
├── backend/          # FastAPI + LangGraph
├── docker/           # DB init scripts
└── docker-compose.yml
```
