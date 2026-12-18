# Mentor & Interview Notes

## Step 1.1 — Workspace Skeleton, Ignore Files & Env Profiles

**Files & Purpose:**

- `.gitignore` — Excludes local secrets, caches, dependencies, logs, and generated files from version control.
- `.dockerignore` — Excludes environment files, Git metadata, caches, and generated dependencies from the root Docker build context.
- `.env.example` — Documents all ten environment variables with placeholder values.
- `.env.dev.example` — Defines the DEV database name, DEBUG logging, and local API URL.
- `.env.qa.example` — Defines the QA database name, INFO logging, and a placeholder QA API URL.
- `.env.prod.example` — Defines the PROD database name, WARNING logging, and a placeholder production API URL.
- `.env` — Provides the active local DEV configuration and is Git-ignored.
- `backend/requirements.txt` — Pins nine backend, database, testing, and linting dependencies to specific versions.
- `backend/app/__init__.py` — Defines the main Python application package.
- `backend/app/api/__init__.py` — Defines the API/controller package.
- `backend/app/models/__init__.py` — Defines the ORM models package.
- `backend/app/schemas/__init__.py` — Defines the Pydantic schemas package.
- `backend/app/services/__init__.py` — Defines the business logic package.
- `backend/app/utils/__init__.py` — Defines the shared utilities package.
- `backend/app/database/__init__.py` — Defines the database access package.
- `backend/tests/.gitkeep` — Preserves the empty test directory in Git.
- `data/.gitkeep` — Preserves the empty data directory in Git.
- `README.md` — Introduces the project and its intended technology stack.

**Why We Built It This Way (Mentor Takeaways):**

- `.gitignore` excludes real environment files while its negation rules allow placeholder templates to be tracked. `.dockerignore` also excludes environment files from the Docker build context, reducing the risk of packaging credentials into images.
- The DEV, QA, and PROD templates use the same variable names with distinct database names and logging levels. Each environment can be configured independently using the same application code.
- `POSTGRES_HOST=db` matches the intended Compose service name. Docker's internal DNS resolves that name between containers, while host-side clients connect through the published port.
- Exact `==` pins make the selected direct dependency versions reproducible. Transitive dependencies still need a lock or constraints file for fully repeatable dependency resolution.
- The package layout establishes boundaries for routing, business rules, persistence, models, schemas, and shared utilities. Empty `__init__.py` files support regular Python package imports as we implement each layer.

**Likely Interview Questions (Q&A):**

**Q1. Why do we need both `.gitignore` and `.dockerignore`?**

Git uses `.gitignore` to exclude untracked local files such as `.env` from version control. Docker uses `.dockerignore` to filter its build context, which reduces image build input and the risk of copying secrets into an image.

**Q2. Why is the database hostname `db`?**

Compose provides DNS resolution for service names on its network, so a future backend container can connect to `db:5432`. A program running directly on the host would need a host-reachable address such as `localhost:5432` in its database URL.

**Q3. How do the environment profiles and dependency pins improve reproducibility?**

Each profile supplies the same settings with environment-specific values, so the application can be deployed without changing source code. Pinned direct dependency versions reduce unexpected changes between installations, although a full lock is needed to pin transitive dependencies too.

## Step 1.2 — Singleton Config, UTC Logger & Custom Exceptions

**Files & Purpose:**

- `backend/app/config.py` — Defines validated application settings and a cached settings accessor.
- `backend/app/utils/logger.py` — Configures a shared UTC application logger with one stdout handler.
- `backend/app/utils/exceptions.py` — Defines a reusable exception hierarchy with HTTP status codes, machine-readable codes, and safe default messages.

**Why We Built It This Way (Mentor Takeaways):**

- `BaseSettings` loads all ten variables, and the `.env` path is resolved from `__file__` so it works independently of the current working directory. `Literal` fields validate the allowed environment and log level values, while `postgres_port: int` converts the port to an integer.
- `SecretStr` masks the password, database URL, and secret key in their normal representations. `hide_input_in_errors=True` hides input values in displayed Pydantic validation errors, and callers must still keep raw secret values out of logs.
- `@lru_cache(maxsize=1)` gives `get_settings()` a process-local Singleton-style cached instance after its first successful load. It avoids repeatedly parsing configuration and gives application modules a common accessor.
- `logging.getLogger("app")` provides a shared named logger. `_logger_lock` protects the handler check and configuration against concurrent calls, `propagate=False` prevents forwarding records to ancestor handlers, and `time.gmtime` supplies UTC timestamps to the stdout formatter. A settings validation failure falls back to `INFO`.
- `AppBaseException` centralizes the public message, status code, and error code. Its subclasses define consistent defaults for common domain failures, ready for a future FastAPI exception handler to produce sanitized JSON responses.

**Likely Interview Questions (Q&A):**

**Q1. How does our cached settings accessor implement the Singleton pattern?**

`get_settings()` uses `@lru_cache(maxsize=1)` to reuse the successfully constructed settings instance within a Python process. Different worker processes maintain their own caches, and tests can call `get_settings.cache_clear()` when they need to reload configuration.

**Q2. How do we protect secrets in configuration and logs?**

`SecretStr` masks sensitive values in ordinary representations, and `hide_input_in_errors=True` suppresses input values in displayed validation errors. We extract a raw value with `.get_secret_value()` only when needed, and the shared logger uses safe application messages instead of logging credentials or raw configuration errors.

**Q3. Why use a shared logger and custom exception hierarchy?**

The named logger centralizes formatting and log levels, and `_logger_lock` with the handler check prevents duplicate initialization during concurrent calls. Custom exceptions allow services to communicate predictable failures through a common message and error code, which a future HTTP exception handler can map to consistent responses.

## Step 1.3 — PostgreSQL 17, SQLAlchemy Engine & Alembic Baseline

**Files & Purpose:**

- `docker-compose.yml` — Defines PostgreSQL 17, required environment variables, port publishing, a named data volume, and the readiness healthcheck.
- `backend/app/database/connection.py` — Defines the declarative base, lazy cached engine, session factory, session dependency, and connectivity check.
- `backend/alembic.ini` — Configures the migration directory, Python import path, and migration logging.
- `backend/alembic/env.py` — Supplies database configuration and ORM metadata to Alembic for online and offline migrations.
- `backend/alembic/script.py.mako` — Defines the reusable migration revision template with upgrade and downgrade functions.
- `backend/alembic/versions/0001_baseline.py` — Establishes the initial empty migration revision with no parent revision.

**Why We Built It This Way (Mentor Takeaways):**

- The `postgres:17-alpine` service requires database credentials through Compose interpolation and stores PostgreSQL data in the `postgres_data` named volume. `pg_isready` checks TCP readiness inside the container, and the `$$` syntax defers expansion of the healthcheck variables to the container.
- `get_engine()` caches the application engine lazily so importing the database module does not load settings or create an engine. `pool_pre_ping=True` checks a pooled connection on checkout, and `hide_parameters=True` hides SQL bound parameters in SQLAlchemy logging and rendered statement errors.
- `SessionLocal` is a session factory, and `get_db()` binds a fresh session to the engine. Its `try/yield/finally` lifecycle guarantees session closure when the dependency finishes and leaves commit decisions to the caller. `check_db_connection()` runs `SELECT 1` and converts `SQLAlchemyError` into a sanitized `DatabaseUnavailableError` (503).
- `Base.metadata` is the shared table metadata used by Alembic. Once ORM models are defined and imported, Alembic can compare their metadata with the database schema to generate candidate migrations.
- Alembic's online mode uses a dedicated engine with `NullPool` because migration connections are short-lived. It wraps migration execution in a transaction and disposes of the engine in `finally`, while the empty `0001_baseline` revision establishes the starting point for subsequent schema changes.

**Likely Interview Questions (Q&A):**

**Q1. How do the Docker named volume and healthcheck improve database reliability?**

The named volume persists PostgreSQL's data independently of the database container, including across container replacement when the volume is retained. `pg_isready` reports whether PostgreSQL is accepting connections, which lets Compose determine service health; the container was verified healthy with PostgreSQL 17.12 during Step 1.3.

**Q2. Why use one engine, separate sessions, and a generator dependency?**

The cached engine manages the shared connection pool, while each `get_db()` call creates its own session for a unit of work. The generator yields the session and closes it in `finally`, releasing resources even if an operation fails; transaction commits remain the caller's responsibility.

**Q3. Why use `Base.metadata`, `NullPool`, and an empty Alembic baseline?**

`Base.metadata` supplies ORM table definitions for schema comparisons, and `NullPool` avoids maintaining reusable connections for a short-lived online migration command. The empty baseline starts the versioned revision history without application tables, and its migration execution is planned for Step 1.4.
