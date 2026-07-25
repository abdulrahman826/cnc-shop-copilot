# CNC Shop Copilot — Backend

FastAPI service backing the CNC Shop Copilot WhatsApp assistant. See
[`../docs/architecture.md`](../docs/architecture.md) for the full architecture
and phase roadmap.

## Local development (venv)

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements-dev.txt
cp .env.example .env   # then fill in real values

uvicorn app.main:app --reload
```

Visit `http://localhost:8000/health` — expect `{"status": "ok"}`.

## Local development (Docker Compose)

```bash
docker-compose up --build
```

Brings up the backend plus a local Postgres instance. The backend is
reachable at `http://localhost:8000`.

## Running tests

```bash
pytest
```

## Database migrations (Alembic)

No models exist yet (Phase 2 adds them). Once they do:

```bash
alembic revision --autogenerate -m "add materials table"
alembic upgrade head
```

## Linting

```bash
ruff check .
```
