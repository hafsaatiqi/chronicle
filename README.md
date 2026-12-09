# Chronicle API

Backend for Chronicle, a book and film tracker with cross-medium recommendations. FastAPI + async SQLAlchemy + Postgres, with Clerk for sign-in. The web frontend lives in [chronicle-web](https://github.com/hafsaatiqi/chronicle-web).

## Run it locally

This gets the API running at `http://localhost:8000`. To see the whole app in a browser, also follow the "Run it locally" section in chronicle-web's README once this is up.

### 1. Prerequisites

- **Python 3.11 or newer** (`python3 --version`)
- **Docker Desktop**, running (it hosts the local Postgres database)
- **Git**
- A free **Clerk** account (sign-in) and a free **TMDB** account (film search)

### 2. Get the keys

| Variable | Where to find it |
| --- | --- |
| `CLERK_PUBLISHABLE_KEY` | [Clerk dashboard](https://dashboard.clerk.com) → your application → **Configure → API keys**. Starts with `pk_test_`. |
| `CLERK_SECRET_KEY` | Same page. Starts with `sk_test_`. Keep it private. |
| `CLERK_ISSUER` | Same page, the **Frontend API URL**, e.g. `https://your-app-name.clerk.accounts.dev` (no trailing slash). |
| `TMDB_API_KEY` | [themoviedb.org](https://www.themoviedb.org) → **Settings → API** → request a developer key, then copy the **API Key** (the short v3 key, not the long "Read Access Token"). |

Book search uses Open Library, which needs no key. The frontend must use the **same Clerk application**, so it gets the same two Clerk keys.

### 3. Create your `.env`

```bash
cp .env.example .env
```

Open `.env` and paste in the four values above. Leave the `POSTGRES_*` and `DATABASE_URL` lines as they are (they match the local database). Make sure `CORS_ORIGINS` includes the frontend's address:

```
CORS_ORIGINS=http://localhost:3000
```

`.env` is gitignored, so your keys stay on your machine.

### 4. Start the database

```bash
docker compose up -d db
```

This starts Postgres 16 on port 5432 and keeps its data in a Docker volume between restarts. `docker compose ps` should show `db` as `healthy` after a few seconds.

### 5. Install Python dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Run `source .venv/bin/activate` again in every new terminal before the commands below.

### 6. Create the tables

```bash
alembic upgrade head
```

Run this again whenever you pull new code that adds a migration (it's safe to run when there's nothing new).

### 7. Start the API

```bash
uvicorn app.main:app --reload
```

`--reload` restarts the server when you edit code. Leave this terminal open; press `Ctrl+C` to stop it.

### 8. Check that it works

- <http://localhost:8000/health> shows `{"status":"ok"}`.
- <http://localhost:8000/docs> shows the interactive API docs.
- <http://localhost:8000/works/search?q=dune> returns a list of books, and `...&medium=FILM` returns films (this confirms your TMDB key).
- Endpoints marked with a lock in `/docs` need a signed-in user; the easiest way to exercise them is through the frontend.

### Stopping and resetting

- Stop the API: `Ctrl+C` in its terminal.
- Stop the database: `docker compose stop db` (data is kept).
- Wipe the database and start fresh: `docker compose down -v`, then steps 4 and 6 again.

### Common problems

- **`Connect call failed ('127.0.0.1', 5432)`**: the database isn't running. Start Docker Desktop, then `docker compose up -d db`.
- **Port 5432 already in use**: another Postgres is running. Stop it, or set `POSTGRES_PORT=5433` and change the port in `DATABASE_URL` to match.
- **`ValidationError ... Field required`** on startup: a variable is missing from `.env`.
- **Browser console says "blocked by CORS policy"**: `CORS_ORIGINS` doesn't include the frontend's exact address (including the port). Fix `.env` and restart the API.
- **Signed in on the frontend but the API answers 401**: the two apps are using different Clerk applications, or `CLERK_ISSUER` doesn't match the Frontend API URL.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -m "not integration"      # unit tests, no database needed
pytest -m integration            # needs the database from step 4
```

If the database isn't running, `pytest -m integration` skips its tests instead of failing them, so check the summary for "skipped" before you trust a green run. Integration tests use a separate `chronicle_test` database, so they never touch your local data.
