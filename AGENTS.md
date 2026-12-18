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


## Mentor & Interview Notes Automation
- After completing any milestone or step (before finishing your response), automatically append a new section to `docs/MENTOR_INTERVIEW_NOTES.md` (create the file if it does not exist; never overwrite earlier entries).
- Use this exact structure for every step:
  1. `## Step X.Y — <Short Title>`
  2. **Files & Purpose:** 1-line summary per file created/edited.
  3. **Why We Built It This Way (Mentor Takeaways):** 3–5 concrete bullets explaining non-obvious design choices, patterns, or security/reliability decisions.
  4. **Likely Interview Questions (Q&A):** 2–3 sharp questions an interviewer or mentor would ask about this step, each with a concise 2–3 sentence answer.