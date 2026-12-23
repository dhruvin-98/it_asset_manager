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

Expected release head: `0004_create_tickets_and_comments (head)`.

| Revision | Purpose |
| --- | --- |
| `0001_baseline` | Initial migration baseline |
| `0002_create_users_table` | User accounts and roles |
| `0003_create_assets_and_assignments` | Inventory and assignment history |
| `0004_create_tickets_and_comments` | Tickets and comments |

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
| SUPPORT | `support@example.test` | Staff ticket workflow, asset assignment/return, assignee directory and reports |
| EMPLOYEE | `employee@example.test` | Own tickets and public comments, authenticated inventory and holiday views |

Public registration always assigns `EMPLOYEE`. Staff can resolve tickets.
Only administrators can close them. Internal comments are visible to staff.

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

The authenticated WebSocket endpoint is `ws://localhost:8000/ws/tickets`.
Clients supporting custom handshake headers can send the bearer header.
Browser clients can connect with
`ws://localhost:8000/ws/tickets?token=<access-token>`. Optional repeated
`ticket_id` parameters restrict ticket subscriptions.

- Missing or invalid tokens are rejected before connection acceptance.
- Staff receive authorized operational events. Employees receive their own
  public ticket events, with internal-comment events excluded.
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

### Reports and CSV security

`ADMIN` and `SUPPORT` can access these report endpoints.

- `GET /reports/summary`
- `GET /reports/tickets.csv`
- `GET /reports/assets.csv`

`EMPLOYEE` receives 403. Each exported CSV cell beginning with `=`, `+`, `-`,
`@`, a tab (`\t`) or a carriage return (`\r`) is prefixed with an apostrophe
before CSV serialization. The CSV writer handles delimiters and quoting so
exported values remain within their intended cells.

### Holiday calendar

`GET /holidays` requires authentication. It accepts a year and two-letter
country code and caches Nager.Date public holiday records. If the provider is
unavailable, cached data is returned when available and the response identifies
the fallback source.

## Release verification

Run from the repository root with the migrated Docker stack running. If backend
source or tests changed after the image was built, refresh the image first with
`docker compose up -d --build backend`.

```powershell
docker compose exec backend python -m pytest -q tests/test_day6_e2e_regression.py tests/test_day3_smoke.py
docker compose exec backend pylint app/ --score=y
docker compose exec backend alembic current
docker compose ps
```

Expected results are 13 passing tests (7 Day 6 and 6 Day 3), Pylint 10.00/10,
migration head `0004_create_tickets_and_comments`, and all three services healthy.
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
       (SELECT count(*) FROM ticket_comments) AS comments;
SELECT role, is_active FROM users ORDER BY id;
"@ | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'
```

Expected counts: `3, 0, 0, 0, 0`. The test suite preserves existing development
records. Use the clean development database for release verification.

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
