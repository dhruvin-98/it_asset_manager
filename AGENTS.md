# Project Guide — IT Asset & Support Ticket Management System

## Stack & Structure
- **Backend (`backend/`):** Python 3.12 (`python:3.12-slim`), FastAPI, SQLAlchemy, Alembic, PostgreSQL 17, Pydantic, Pytest, Pylint.
- **Frontend (`frontend/`):** React + Vite.
- **Architecture:** Strict layered backend inside `backend/app/` (`api/` -> `services/` -> `database/` repositories -> PostgreSQL). Keep routes thin (no SQL or business rules in `api/`).
- **Infrastructure:** Docker Compose (`db`, `backend`, `frontend`) with `DEV`, `QA`, and `PROD` env templates.

## 4 Locked Business Rules
1. **Employee-only self-registration:** `POST /auth/register` always creates `EMPLOYEE`; only `ADMIN` can create or assign `ADMIN`/`SUPPORT` roles.
2. **Admin-controlled ticket closure:** Only `ADMIN` can transition a ticket from `RESOLVED` to `CLOSED`.
3. **Elapsed-hour SLA from `created_at`:** `CRITICAL=2h`, `HIGH=4h`, `MEDIUM=8h`, `LOW=24h`; priority updates recalculate from `created_at`.
4. **Authorized WebSocket broadcasts after DB commit:** Emit ticket events only after PostgreSQL commits and only to authorized users.

## Working Rules
- Follow only the current step's scope—do not generate future features or empty stubs early.
- Use structured logging (`logging`), never `print()`; return sanitized HTTP errors; never hardcode secrets.
- Keep verification commands quiet (`pytest -q`, `pylint app/ --score=y`).
- Never run `git commit` or `git push` automatically.