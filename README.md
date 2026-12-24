# Smart IT Asset & Support Ticket Management System

Capstone 1 manages IT assets, assignment history, support tickets, SLA deadlines,
live operational updates, reporting and user accounts with role-based access.

The stack uses FastAPI (Python 3.12), SQLAlchemy 2.x, Alembic, PostgreSQL 17,
React 19, Vite and Nginx, orchestrated with Docker Compose.

## Local startup

Prerequisite: Docker Desktop with Docker Compose v2. Run these commands from
the repository root in PowerShell. Run Python migrations, tests and Pylint
inside Docker because the host Python environment lacks backend dependencies.

### 1. Configure the environment

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit your private `.env` and replace both secret placeholders with independently
generated values. Run this command twice in your private terminal.

```powershell
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_hex(32))"
```

- Use the database password in both `POSTGRES_PASSWORD` and the password
  component of `DATABASE_URL`. Keep the database name, user, host and port
  consistent. The backend connects to the Compose service `db`.
- Use the second value for `SECRET_KEY`, which signs access tokens.
- Keep `APP_ENV=DEV` for local seed operations and
  `VITE_API_URL=http://localhost:8000` for the browser.
- Keep `.env` private. Only the placeholder template belongs in Git. An existing
  PostgreSQL volume retains its database credentials. Changing `.env` alone
  does not rotate the password inside that volume.

### 2. Start the database and backend

```powershell
docker compose up -d --build db backend
docker compose ps
```

Wait until both services are healthy. PostgreSQL persists data in the named
`postgres_data` volume.

### 3. Apply database migrations

```powershell
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
```

Expected release head: `0005_security_audit_history (head)`.

| Revision | Purpose |
| --- | --- |
| `0001_baseline` | Initial migration baseline |
| `0002_create_users_table` | User accounts and roles |
| `0003_create_assets_and_assignments` | Inventory and assignment history |
| `0004_create_tickets_and_comments` | Tickets and comments |
| `0005_security_audit_history` | LOST asset status, audit history, activity logs and token revocation |

### 4. Seed starter accounts

```powershell
docker compose exec backend python -m app.database.seed
```

The development-only command inserts missing starter accounts and prints their
individually generated passwords only when they are created. Save those
credentials privately at first seeding. Re-running the command is idempotent
by email and preserves existing passwords.

| Role | Development account | Access |
| --- | --- | --- |
| ADMIN | `admin@example.test` | User management, inventory administration, staff reports and ticket closure |
| SUPPORT | `support@example.test` | Assigned-ticket workflow, asset assignment/return, assignee directory and reports |
| EMPLOYEE | `employee@example.test` | Own tickets and public comments, authenticated inventory and holiday views |

Accounts are provisioned by administrators through the Admin panel or `POST /users`.
Public `POST /auth/register` is disabled and returns 403. Employees create tickets
and view their own requests. Administrators view all tickets and assign them;
support agents view, resolve and reassign only their assigned tickets. Only
administrators can close tickets. Internal comments are visible to authorized staff.

### 5. Build and start the frontend

```powershell
docker compose build frontend
docker compose up -d frontend
docker compose ps
```

Windows Application Control blocks local Rollup in the development environment.
Build the production frontend inside Docker, where Vite compiles the application
and Nginx serves the build.

| Service | Local address |
| --- | --- |
| Frontend | <http://localhost:5173> |
| Backend API | <http://localhost:8000> |
| Interactive API documentation | <http://localhost:8000/docs> |
| API and database health | <http://localhost:8000/health> |
| PostgreSQL | `localhost:5432` |

Open the frontend at `http://localhost:5173` and sign in with a seeded account.
Verify `db`, `backend` and `frontend` are healthy.

## API and data integrity

### Authentication and live updates

REST requests use `Authorization: Bearer <access-token>`. Access tokens expire
after 30 minutes. The backend checks the active database user and current role.
Logout persists the token's unique identifier until expiry. REST and WebSocket
authentication reject revoked tokens; tokens issued before revision 0005 must sign in again.

The authenticated WebSocket endpoint is `ws://localhost:8000/ws/tickets`.
Clients supporting custom handshake headers can send the bearer header.
Browser clients can connect with
`ws://localhost:8000/ws/tickets?token=<access-token>`. Optional repeated
`ticket_id` parameters restrict ticket subscriptions.

- Missing or invalid tokens are rejected before connection acceptance.
- Administrators receive all ticket events; support agents receive events for their
  assigned tickets. Former assignees receive a detail-free `tickets.scope_changed`
  refresh notification. Employees receive their own public ticket events, with
  internal-comment events excluded.
- Ticket events are published after successful commits. Failed transactions
  roll back and produce no corresponding events.
- Send the text `ping` to receive `{"type":"pong"}`. The server rechecks
  authorization before delivering queued events.
- Treat query tokens as sensitive. The application clears the handshake query
  string from its access-log scope. Use encrypted HTTPS/WSS transport outside
  a trusted local environment.

### Asset lifecycle and SLA

Asset assignment, reassignment and return preserve assignment history and update
status atomically. Ticket creation supports automatic classification and UTC SLA
deadlines. Resolved or closed tickets retain their recorded SLA outcome.
Employees can view only their currently assigned assets and their own assignment history.
`MAINTENANCE` represents the capstone's `UNDER_REPAIR` state; `LOST` is also supported.
Administrators can update the priority of active tickets with `PATCH /tickets/{ticket_id}/priority`.
The SLA deadline is recalculated from the original creation timestamp.

### Persistent audit history

`GET /tickets/{ticket_id}/history` respects ticket ownership and assignment scope.
`GET /activity-logs` requires ADMIN and supports actor, action, entity type, entity ID,
outcome, offset and limit filters. Business writes record safe identifiers and field
changes within the same transaction, without passwords, tokens or ticket text.

### Reports and CSV security

`ADMIN` and `SUPPORT` can access these report endpoints.

- `GET /reports/summary`
- `GET /reports/tickets.csv`
- `GET /reports/assets.csv`

`EMPLOYEE` receives 403. Ticket analytics and exports cover all tickets for
administrators and assigned tickets for support agents. Asset reports are unchanged.
Each exported CSV cell beginning with `=`, `+`, `-`,
`@`, a tab (`\t`) or a carriage return (`\r`) is prefixed with an apostrophe
before CSV serialization. The CSV writer handles delimiters and quoting so
exported values remain within their intended cells.

### Holiday calendar

`GET /holidays` requires authentication. It accepts a year and two-letter
country code and caches Nager.Date public holiday records. If the provider is
unavailable, cached data is returned when available and the response identifies
the fallback source.

## Architecture Diagram

```mermaid
flowchart LR
    Browser[React browser UI] -->|Static SPA| Nginx[Nginx]
    Browser -->|REST / JWT| API[FastAPI routes]
    Browser <-->|WebSocket updates| WS[FastAPI WebSocket endpoint]
    API --> Services[Domain services]
    Services --> Repos[SQLAlchemy repositories]
    Repos --> DB[(PostgreSQL 17)]
    Services -->|Transactional audit and domain writes| DB
    Services -->|After commit| Manager[WebSocket manager]
    Manager --> WS
    API --> Holiday[holiday_client]
    Holiday -->|HTTPS / httpx| Nager[Nager.Date API]
```

REST routes enforce role dependencies and services enforce resource-level
permissions. WebSocket events refresh the authorized queue and ticket detail.
Holiday lookup has a bounded cache and fallback. Priority overrides recalculate
SLA from the original creation timestamp.

## Database ER Diagram

Selected fields and foreign keys from the models through migration
`0005_security_audit_history`. The activity log's generic entity ID is a
logical reference, while its nullable actor ID is a foreign key.

```mermaid
erDiagram
    users ||--o{ asset_assignments : receives
    users ||--o{ asset_assignments : assigns
    assets ||--o{ asset_assignments : tracks
    users ||--o{ tickets : requests
    users o|--o{ tickets : handles
    assets o|--o{ tickets : concerns
    tickets ||--o{ ticket_comments : contains
    users ||--o{ ticket_comments : authors
    tickets ||--o{ ticket_history : records
    users ||--o{ ticket_history : changes
    users o|--o{ activity_logs : performs
    users {
        int id PK
        string email UK
        string role
        boolean is_active
    }
    assets {
        int id PK
        string asset_tag UK
        string serial_number UK
        string status
        jsonb specs_json
    }
    asset_assignments {
        int id PK
        int asset_id FK
        int user_id FK
        int assigned_by_id FK
        datetime assigned_at
        datetime returned_at
    }
    tickets {
        int id PK
        int requester_id FK
        int assignee_id FK
        int asset_id FK
        string status
        string priority
        string category
        datetime created_at
    }
    ticket_comments {
        int id PK
        int ticket_id FK
        int author_id FK
        text body
        boolean is_internal
    }
    ticket_history {
        int id PK
        int ticket_id FK
        int actor_id FK
        string field_changed
        text old_value
        text new_value
        datetime created_at
    }
    activity_logs {
        int id PK
        int actor_id FK
        string action
        string entity_type
        int entity_id
        string outcome
        jsonb details
        datetime created_at
    }
```

A partial unique index permits only one unreturned assignment per asset.

## SOLID Principles Mapping

| Principle | Implementation in `backend/app/` |
| --- | --- |
| Single responsibility | `services/ticket_classifier.py` classifies text, `sla_engine.py` calculates SLA, and `ticket_service.py` enforces ticket workflow. |
| Open/closed | `services/asset_oop.py` defines abstract `Asset` and category-specific subclasses such as `Laptop` and `Monitor`. New category behavior can extend the hierarchy, with the service registry and persisted enum updated when a new category is supported. |
| Liskov substitution | Concrete `Asset` subclasses satisfy the common `validate_specs()` and `summary()` contracts using their category-specific `AssetSpec`. |
| Interface segregation | `schemas/ticket.py` uses focused request models such as `TicketAssignRequest` and `TicketPriorityUpdateRequest`, and repositories expose focused operations. |
| Dependency inversion | FastAPI routes receive authenticated users and SQLAlchemy sessions via `Depends`, including `database/connection.py:get_db`. Service functions accept sessions explicitly, enabling dependency replacement in tests. This is partial dependency inversion because services still use concrete SQLAlchemy repositories. |

## DEV / QA / PROD Profile Guide

| Profile template | APP_ENV | LOG_LEVEL | Intended use |
| --- | --- | --- | --- |
| [DEV](.env.dev.example) | DEV | DEBUG | Local development and seeded smoke tests |
| [QA](.env.qa.example) | QA | INFO | Isolated integration and regression environment |
| [PROD](.env.prod.example) | PROD | WARNING | Deployed application with managed secrets |

Choose the template and populate the environment-specific values in a local
`.env`. Compose reads that file for backend settings and interpolation, and
passes `VITE_API_URL` as a frontend build argument. Rebuild the frontend when
the public API URL changes. Use separate databases and credentials for each
environment, unique strong JWT keys, HTTPS in QA/PROD, and restrict network
access to PostgreSQL. Apply migrations before service verification. Seed only
the intended local/test database. The profile names are validated by
`config.Settings` and the log level configures logging.

## SonarLint Setup & Notes

Install SonarQube for IDE (formerly SonarLint) in VS Code, enable Python and
JavaScript/TypeScript analysis, and open the repository root. If a SonarQube
project is available, use connected mode to inherit its quality profile.
Review Problems for new findings in changed files. Focus on unused variables,
complex control flow, duplicated logic, unsafe credentials and HTML injection.
Use React text rendering for comments and audit values, and keep API errors
sanitized. The local checkJs, ESLint and Pylint commands below provide
reproducible checks. SonarLint is an additional IDE review; no SonarLint scan
or findings count is asserted here.

## Sample API Requests & Responses

See [API examples](docs/API_EXAMPLES.md) for redacted request and response
samples for triage, comments, change history and activity logs.

## Release verification

Run from the repository root with the migrated Docker stack running. If backend
source or tests changed after the image was built, refresh the image first with
`docker compose up -d --build backend`.

```powershell
docker compose exec backend python -m pytest -q
docker compose exec backend pylint app/ --score=y
docker compose exec backend alembic current
docker compose ps
```

Expected results are 48 passing tests, Pylint 10.00/10,
migration head `0005_security_audit_history`, and all three services healthy.
Pytest currently reports one Starlette/AnyIO dependency deprecation warning.

The regression tests use PostgreSQL savepoints and roll back their mutations.
On the clean development baseline, verify three active seeded accounts and zero
assets, assignments, tickets and comments with a read-only query.

```powershell
@"
SELECT (SELECT count(*) FROM users) AS users,
       (SELECT count(*) FROM assets) AS assets,
       (SELECT count(*) FROM asset_assignments) AS assignments,
       (SELECT count(*) FROM tickets) AS tickets,
       (SELECT count(*) FROM ticket_comments) AS comments,
       (SELECT count(*) FROM ticket_history) AS ticket_history,
       (SELECT count(*) FROM activity_logs) AS activity_logs,
       (SELECT count(*) FROM revoked_tokens) AS revoked_tokens;
SELECT role, is_active FROM users ORDER BY id;
"@ | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'
```

Expected counts for a fresh seed before user sign-in: `3, 0, 0, 0, 0, 0, 0, 0`.
Authentication and business activity create audit records during ordinary operation.
The test suite preserves existing development records.

### Frontend static checks (PowerShell)

The optional verification tools can be installed into ignored `node_modules`
without changing the package manifest or lockfile. In a fresh checkout, run:

```powershell
Set-Location frontend
npm ci --no-audit --no-fund
npm install --no-save --package-lock=false typescript@5.9.3 @types/react@19 @types/react-dom@19 eslint@9 @eslint/js@9 eslint-plugin-react@7 globals@14
```

With the tools installed, run the following from the frontend directory.

```powershell
$src = Get-ChildItem src -Recurse -File -Include *.js,*.jsx | ForEach-Object FullName
& .\node_modules\.bin\tsc.cmd --noEmit --allowJs --checkJs --jsx react-jsx --module esnext --moduleResolution bundler --target es2022 --skipLibCheck --types vite/client @src
```

Use this one-off JSX-aware ESLint configuration with recommended JavaScript
rules, browser globals and JSX variable usage checking.

```powershell
@'
const { ESLint } = require("eslint");
const js = require("@eslint/js");
const react = require("eslint-plugin-react");
const globals = require("globals");

(async () => {
  const eslint = new ESLint({
    overrideConfigFile: true,
    overrideConfig: [{
      files: ["src/**/*.{js,jsx}"],
      languageOptions: {
        ecmaVersion: "latest",
        sourceType: "module",
        parserOptions: { ecmaFeatures: { jsx: true } },
        globals: globals.browser,
      },
      plugins: { react },
      rules: { ...js.configs.recommended.rules, "react/jsx-uses-vars": "error" },
    }],
  });
  const results = await eslint.lintFiles(["src"]);
  const formatter = await eslint.loadFormatter("stylish");
  console.log(formatter.format(results));
  const errors = results.reduce((total, result) => total + result.errorCount, 0);
  const warnings = results.reduce((total, result) => total + result.warningCount, 0);
  console.log(results.length + " modules, " + errors + " errors, " + warnings + " warnings");
  process.exitCode = errors || warnings ? 1 : 0;
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
'@ | node
```

Both checks should pass all 13 frontend modules with zero errors or warnings.
Return to the repository root for Docker commands.

## Operating the local stack

```powershell
docker compose ps
docker compose logs --tail=50 backend
docker compose logs --tail=50 frontend
docker compose logs --tail=50 db
docker compose down
```

Use the health endpoint and service logs to diagnose startup issues. Check port
availability and consistent configuration if a service fails to become healthy.
Ordinary `docker compose down` removes containers while preserving the named
PostgreSQL volume.
