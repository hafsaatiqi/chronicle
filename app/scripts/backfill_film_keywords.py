"""Add TMDB keywords to films that were ingested before keywords were fetched.

Safe to re-run. Makes one TMDB request per film in the catalog. Run it once after deploying, in
whichever of these ways reaches your database:

1. Inside the deployed service (recommended; it already has DATABASE_URL and TMDB_API_KEY):

       railway ssh
       python -m app.scripts.backfill_film_keywords

2. From your own machine, from the repo root. The app's settings load at startup, so every required
   variable must be set: DATABASE_URL, TMDB_API_KEY, CLERK_PUBLISHABLE_KEY, CLERK_SECRET_KEY and
   CLERK_ISSUER. Either `railway run` (injects the service's variables) or a `.env` file in the repo
   root (see .env.example) covers them. Railway's DATABASE_URL uses the private network
   (`*.railway.internal`), which your machine can't reach, so override just that one with the Postgres
   service's DATABASE_PUBLIC_URL (`postgres://` URLs are fine):

       railway run sh -c 'DATABASE_URL="$DATABASE_PUBLIC_URL" python -m app.scripts.backfill_film_keywords'

   (`railway run` uses the linked service's variables; if DATABASE_PUBLIC_URL isn't among them, add a
   reference to it on that service, or paste the value from the Postgres service.)
"""
import asyncio
import os
import sys

from sqlalchemy.engine import make_url

from app.core.config import settings
from app.core.db import AsyncSessionLocal, engine
from app.services.work_service import WorkService

_PRIVATE_HOST_SUFFIX = ".railway.internal"


def private_host_hint(database_url: str, running_on_railway: bool) -> str | None:
    """A hint if this run can't reach the database: a Railway private host, used from outside Railway."""
    host = make_url(database_url).host or ""
    if host.endswith(_PRIVATE_HOST_SUFFIX) and not running_on_railway:
        return (
            f"DATABASE_URL points at {host}, which is only reachable inside Railway. Run this with "
            "`railway ssh`, or set DATABASE_URL to the Postgres service's DATABASE_PUBLIC_URL."
        )
    return None


async def main() -> None:
    hint = private_host_hint(settings.database_url, running_on_railway="RAILWAY_ENVIRONMENT" in os.environ)
    if hint:
        sys.exit(hint)
    try:
        async with AsyncSessionLocal() as session:
            updated, failed = await WorkService(session).backfill_film_keywords()
    finally:
        await engine.dispose()
    print(f"Films updated: {updated}. TMDB failures (re-run to retry): {failed}.")


if __name__ == "__main__":
    asyncio.run(main())
