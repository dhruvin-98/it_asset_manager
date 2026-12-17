# IT Asset Management

## Run with Docker Compose

Use the local `.env` if present. On a fresh checkout, copy `.env.example` to
`.env` and replace the database password and secret key placeholders.

```sh
docker compose up --build -d
docker compose exec backend alembic upgrade head
docker compose ps
```

Open [System health](http://localhost:5173) for the live API and PostgreSQL
status. The API is also available at [GET /health](http://localhost:8000/health).

Copy one of the DEV, QA, or PROD examples to a local environment file and fill in
its deployment values. For a separate local stack and database volume, pass both
the project name and environment file, for example
`docker compose --env-file .env.qa -p itam-qa up --build -d`. Stop the other local
stack first to free ports 8000 and 5173. Set `CORS_ORIGINS` as a JSON array of
origins.

Run `docker compose exec backend pylint app/` to lint the backend.
