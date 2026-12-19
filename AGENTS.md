# Project Rules — IT Asset & Support Ticket Management System

## Stack & Environment
- Backend: Python 3.12 (FastAPI, SQLAlchemy 2.x, Alembic, Pydantic-Settings) inside Docker (`backend/`).
- Database: PostgreSQL 17 (`postgres:17-alpine`, service `db`, volume `postgres_data`).
- Frontend: React + Vite served via Nginx in Docker (`frontend/`, port `5173`).
- Local host has Python 3.15 without backend deps—always run `alembic`, `pytest`, `python -m app.*`, and `pylint` inside Docker (`docker compose exec backend ...`).

## Architecture & Security Standards
- Keep changes minimal and scoped strictly to the files requested in the current step.
- Never hardcode secrets, passwords, or JWT keys; read secrets via `get_settings()` (`SecretStr` + `.get_secret_value()`).
- Use `get_db()` generator sessions (`try / yield / finally`) and `pool_pre_ping=True`, `hide_parameters=True`.
- Raise subclasses of `AppBaseException` so global handlers return sanitized JSON (`{"error_code", "message"}`).
- Log structured UTC events via `get_logger()` to `stdout`; never log passwords, tokens, or raw SQL parameters.

## Core Business Rules (Day 2+)
- Roles: `ADMIN`, `SUPPORT`, `EMPLOYEE`.
- Public `POST /auth/register` must always assign `EMPLOYEE` (ignore any client-supplied role).
- Asset lifecycle actions (`assign`, `reassign`, `return`) run inside atomic DB transactions.
- Ticket status transitions enforce workflow rules; only `ADMIN` can move `RESOLVED` -> `CLOSED`.

## Verification Commands
- `docker compose exec backend alembic upgrade head`
- `docker compose exec backend pylint app/ --score=y`
- Keep Pylint clean (target `10.00/10` or explicitly justify narrow exemptions).

## Mentor & Interview Notes Automation
- After completing any step, append a new section to `docs/MENTOR_INTERVIEW_NOTES.md` (git-ignored; never overwrite earlier entries) with:
  1. `## Step X.Y — <Short Title>`
  2. **Files & Purpose:** 1-line summary per file.
  3. **Why We Built It This Way (Mentor Takeaways):** 3–5 concrete bullets.
  4. **Likely Interview Questions (Q&A):** 2–3 concise Q&As.
- Sync a concise summary block (no clutter/tables) to Notion page `Capstone 1 — IT Asset & Ticket System` via Notion MCP. Never overwrite or delete earlier entries.
- Do NOT run `git commit` unless explicitly asked.