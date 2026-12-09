"""Add TMDB keywords to films that were ingested before keywords were fetched.

Run once after deploying, from the repo root (locally, or with `railway run`):

    python -m app.scripts.backfill_film_keywords

Safe to re-run. Makes one TMDB request per film in the catalog.
"""
import asyncio

from app.core.db import AsyncSessionLocal, engine
from app.services.work_service import WorkService


async def main() -> None:
    try:
        async with AsyncSessionLocal() as session:
            updated, failed = await WorkService(session).backfill_film_keywords()
    finally:
        await engine.dispose()
    print(f"Films updated: {updated}. TMDB failures (re-run to retry): {failed}.")


if __name__ == "__main__":
    asyncio.run(main())
