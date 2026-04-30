# Document Processing System

JSON Execution Envelope pipeline: **Validate → AI Match → Decide → Deliver**

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env        # add your OPENAI_API_KEY
fastapi dev app/main.py
```

Tests (no API key needed):

```bash
pytest tests/ -v
```

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Liveness check |
| `POST` | `/validate` | Schema + confidence + date validation |
| `POST` | `/match` | LLM-based HS code matching |
| `POST` | `/process` | Full pipeline |

## What's Implemented

- Schema validation with HTTP 422 on missing required fields
- Confidence scoring against dynamic threshold from `processing_instructions`
- `ship_date` business rule (not future, not older than 365 days)
- Decision routing: `auto_approve` / `hitl_review` / `rejected`
- Audit trail appended on every step (never overwritten)
- LLM matching via OpenAI using `httpx.AsyncClient` (10s timeout)
- Graceful LLM fallback on timeout, HTTP error, or bad JSON → `no_match`
- `match_confidence < 0.70` forces `hitl_review`
- `/process` skips matching when `commodity_code` confidence is sufficient
- 10 pytest cases covering all required scenarios

## What's Skipped

| Item | Reason |
|------|--------|
| Persistent storage | Spec uses in-memory dataset; each envelope is stateless |
| Auth | Not in spec; belongs at API Gateway layer in AWS deployment |
| Docker | Optional per spec; `fastapi dev` covers local use |
| structlog | Optional per spec; standard `logging` is a drop-in swap |
| Whisper API / Office 365 | Separate agents in the broader Interview BOT diagram, not this sub-task |
