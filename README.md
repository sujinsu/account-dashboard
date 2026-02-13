# account-dashboard

Full-stack scaffold with:
- Backend: FastAPI, PostgreSQL, Alembic, JWT auth
- Frontend: React + TypeScript + Tailwind CSS
- Infra: Docker Compose with PostgreSQL and Redis

## Project layout

```text
account-dashboard/
  backend/
  frontend/
  docker-compose.yml
  package.json
```

## Quick start

1. Copy `.env.example` to `.env` and adjust values if needed.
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

Use `docker compose up --build` to run backend + frontend + postgres + redis.

## Root scripts

- `npm run dev`: run backend and frontend in parallel
- `npm run test`: run backend and frontend tests
- `npm run lint`: run backend and frontend linters
