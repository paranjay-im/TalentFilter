# TalentFilter - Automated Resume Screening System

A local-first, full-stack web application that leverages the Claude `resume_screening_skill` to evaluate candidate resumes against a Job Description (JD). Built with **FastAPI**, **React + Vite**, **Celery**, **Redis**, and **SQLite**.

## Architecture Overview

```
Frontend (React 18 + Tailwind + Vite)
   |
   | HTTP / SSE
   v
FastAPI Backend (Python)
   |-- Document Parser (PDF, DOCX, TXT)
   |-- LLM Gateway (Anthropic Claude API)
   |-- SQLite Database
   |-- Redis Pub/Sub (SSE events)
   |
   | Celery Tasks
   v
Pipeline Stages:
  Stage 0  - Document Extraction (pypdf, python-docx)
  Stage 0.5 - PII Redaction (Claude Haiku 4.5)
  Stage 1  - JD Normalization (Claude Haiku 4.5)
  Stage 2  - Resume Normalization (Claude Haiku 4.5)
  Stage 3  - Rubric Evaluation & Scoring (Claude Haiku 4.5)
```

## Project Structure

```
TalentFilter/
├── resume_screening_skill/                  # Claude skill (prompts, schemas, configs)
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry point
│   │   ├── config.py            # Settings & env vars
│   │   ├── database.py          # SQLAlchemy setup
│   │   ├── models.py            # DB models (Job, Candidate)
│   │   ├── schemas.py           # Pydantic models
│   │   ├── celery_app.py        # Celery configuration
│   │   ├── tasks.py             # Celery pipeline tasks
│   │   ├── routers/
│   │   │   └── jobs.py          # API routes (uploads, SSE, status)
│   │   └── services/
│   │       ├── document_parser.py   # Stage 0 extraction
│   │       ├── llm_gateway.py       # Anthropic Claude API client
│   │       └── sse_manager.py       # Redis pub/sub for SSE
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.tsx                  # Main app
│   │   ├── api.ts                   # API client
│   │   ├── types.ts                 # TypeScript types
│   │   ├── components/
│   │   │   ├── UploadZone.tsx       # Drag & drop upload
│   │   │   ├── Leaderboard.tsx      # Ranked results table
│   │   │   └── CandidateDetail.tsx  # Expanded candidate view
│   │   └── index.css
│   ├── package.json
│   ├── vite.config.ts
│   └── tailwind.config.js
├── data/                        # SQLite DB, uploads, & logs (created at runtime)
├── .env                         # Environment variables
└── start.sh                     # Startup script
```

## Prerequisites

- Python 3.10+
- Node.js 20+ (for frontend development/build)
- Redis server (`redis-server`)
- Anthropic API key

## Quick Start

### 1. Environment Setup

Copy the example env file and add your Anthropic API key:

```bash
cp .env.example .env
# Edit .env and set ANTHROPIC_API_KEY=...
# If your team uses a custom Anthropic gateway, also set ANTHROPIC_BASE_URL=...
# Team gateways may require a gateway-specific model ID in ANTHROPIC_DEFAULT_MODEL.
```

### 2. Install Backend Dependencies

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r backend/requirements.txt
```

### 3. Install Frontend Dependencies (optional for development)

```bash
cd frontend
npm install
npm run build
cd ..
```

### 4. Start Redis

```bash
redis-server
```

### 5. Start the Application

Use the provided script to start both the Celery worker and FastAPI server:

```bash
./start.sh
```

Or start them manually in separate terminals:

**Terminal 1 - Celery Worker:**
```bash
cd backend
source ../venv/bin/activate
PYTHONPATH=$(pwd) celery -A app.celery_app worker --loglevel=info --concurrency=3
```

**Terminal 2 - FastAPI Server:**
```bash
cd backend
source ../venv/bin/activate
PYTHONPATH=$(pwd) uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 6. Open the App

Navigate to `http://localhost:8000` in your browser.

The default API key is `dev-api-key-change-me` (set in `.env`).

## How to Use

1. Click **"Create Screening Job"**.
2. Upload a **Job Description** (PDF, DOCX, or TXT).
3. Upload one or more **Resumes**.
4. Click **"Start Screening"**.
5. Watch real-time progress via Server-Sent Events.
6. View the ranked leaderboard with scores, recommendations, and detailed evidence.
7. Click any candidate row to expand their full evaluation (category scores, matched/missing skills, strengths, gaps, evidence).
8. Export results to CSV.

## Pipeline Details

The system implements the full 5-stage DAG from the Claude skill:

| Stage | Description | Model | Parallel |
|-------|-------------|-------|----------|
| 0 | Extract text from PDF/DOCX/TXT | Non-LLM | - |
| 0.5 | Redact PII (names, contacts) | Claude Haiku 4.5 | Per resume |
| 1 | Normalize JD into structured JSON | Claude Haiku 4.5 | Once per job |
| 2 | Normalize resume into structured JSON | Claude Haiku 4.5 | Per resume (parallel) |
| 3 | Evaluate & score against rubric | Claude Haiku 4.5 | Per resume (parallel) |

The rubric preset (software_engineer, product_manager, etc.) is **auto-detected** from the JD text.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/jobs` | Create a new job |
| POST | `/api/jobs/{id}/jd` | Upload JD file |
| POST | `/api/jobs/{id}/resumes` | Upload resume files |
| POST | `/api/jobs/{id}/start` | Start screening pipeline |
| GET | `/api/jobs/{id}` | Get job status & results |
| GET | `/api/jobs/{id}/events` | SSE stream for real-time updates |

All endpoints require the header `X-API-Key` (except SSE which uses `?api_key=...`).

## Configuration

Key environment variables in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `API_KEY` | `dev-api-key-change-me` | API authentication key |
| `ANTHROPIC_API_KEY` | - | Your Anthropic API key |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | Anthropic API base URL or team gateway URL |
| `ANTHROPIC_DEFAULT_MODEL` | `anthropic/claude-haiku-4-5` | Fallback Claude model or team-gateway model ID |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection |
| `DEBUG` | `true` | Enable debug mode & pretty logs |
| `REDACT_PII` | `true` | Enable PII redaction stage |
| `MAX_RESUMES_PER_JOB` | `20` | Max resumes per screening |

## Data Storage

- **Database:** SQLite file at `data/db.sqlite`
- **Uploads:** Local filesystem at `data/uploads/{job_id}/`
- **Logs:** Structured JSON/console logs

No external cloud services (S3, Postgres, etc.) are required.

## Error Handling

- **Unreadable files:** Marked as `failed` with a descriptive error; other resumes continue processing.
- **LLM invalid JSON:** Retried once automatically.
- **API timeouts:** Retried once with exponential backoff.
- **Rate limiting:** Handled gracefully by the Anthropic API.

## Development

### Frontend Development Server

```bash
cd frontend
npm run dev
```

The Vite dev server runs on `http://localhost:5173` and proxies `/api` to `http://localhost:8000`.

### Rebuilding Frontend

```bash
cd frontend
npm run build
```

FastAPI automatically serves the built files from `frontend/dist/`.

### Running Tests

Backend import validation:
```bash
cd backend
source ../venv/bin/activate
PYTHONPATH=$(pwd) python -c "from app.main import app; print('OK')"
PYTHONPATH=$(pwd) python -c "from app.celery_app import celery_app; print('Celery OK')"
```

## License

MIT
