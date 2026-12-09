from app.scripts.backfill_film_keywords import private_host_hint

PRIVATE = "postgresql+asyncpg://u:p@postgres.railway.internal:5432/railway"
PUBLIC = "postgresql+asyncpg://u:p@shinkansen.proxy.rlwy.net:41234/railway"


def test_private_railway_host_from_outside_railway_gets_a_hint():
    hint = private_host_hint(PRIVATE, running_on_railway=False)
    assert hint is not None and "DATABASE_PUBLIC_URL" in hint and "railway ssh" in hint


def test_private_host_inside_railway_is_fine():
    assert private_host_hint(PRIVATE, running_on_railway=True) is None


def test_public_or_local_url_is_fine():
    assert private_host_hint(PUBLIC, running_on_railway=False) is None
    assert private_host_hint("postgresql+asyncpg://u:p@localhost:5432/chronicle", running_on_railway=False) is None
