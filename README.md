# InsightFlow

Clean full-stack base with:
- Backend: FastAPI, SQLAlchemy, Alembic
- Frontend: React + TypeScript + Tailwind CSS
- Infra: Docker Compose with PostgreSQL and Redis

## Project layout

```text
insightflow/
  backend/
  frontend/
  docker-compose.yml
  package.json
```

## Quick start

1. Copy `.env.example` to `.env`.
2. Backend setup:
   - `cd backend`
   - `python -m venv .venv`
   - `.venv\Scripts\activate`
   - `pip install -r requirements.txt`
   - `alembic upgrade head`
3. Frontend setup:
   - `cd frontend`
   - `npm install`
4. Root scripts:
   - `cd ..`
   - `npm install`
   - `npm run dev`

## Docker

Run all services with:

```bash
docker compose up --build
```

## Root scripts

- `npm run dev`: run backend and frontend in parallel
- `npm run test`: run backend and frontend tests
- `npm run lint`: run backend and frontend linters
