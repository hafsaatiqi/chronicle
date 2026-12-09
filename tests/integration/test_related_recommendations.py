"""Related-tag matching through the real HTTP stack and real Postgres: a user's theme tag reaches
works tagged with related themes in another medium, and co-occurrence is learned from the catalog."""
import pytest

from app.schemas.work import WorkCreate
from app.services.open_library_service import OpenLibraryService
from app.services.tmdb_service import TMDBService

pytestmark = pytest.mark.integration

BOOKS = [
    WorkCreate(medium="BOOK", title="Blood Meridian", creator="Cormac McCarthy", external_id="OL-BM", subjects=["Western"]),
]
FILMS = [
    WorkCreate(medium="FILM", title="The Godfather", creator="Coppola", external_id="TMDB-GF",
               subjects=["Crime", "Drama", "mafia"]),
    WorkCreate(medium="FILM", title="Goodfellas", creator="Scorsese", external_id="TMDB-GFL",
               subjects=["Crime", "mafia", "biography"]),
    WorkCreate(medium="FILM", title="Knives Out", creator="Rian Johnson", external_id="TMDB-KO",
               subjects=["Crime", "Mystery", "whodunit"]),
    WorkCreate(medium="FILM", title="Paddington", creator="Paul King", external_id="TMDB-PAD",
               subjects=["Family", "Comedy"]),
    # heist + "professional criminal" share 3 works, and so do heist + "los angeles"
    WorkCreate(medium="FILM", title="Heat", creator="Michael Mann", external_id="TMDB-HEAT",
               subjects=["heist", "professional criminal", "los angeles"]),
    WorkCreate(medium="FILM", title="Thief", creator="Michael Mann", external_id="TMDB-THIEF",
               subjects=["heist", "professional criminal", "los angeles"]),
    WorkCreate(medium="FILM", title="Ronin", creator="John Frankenheimer", external_id="TMDB-RONIN",
               subjects=["heist", "professional criminal", "los angeles"]),
    WorkCreate(medium="FILM", title="Collateral", creator="Michael Mann", external_id="TMDB-COLL",
               subjects=["professional criminal", "taxi"]),
    WorkCreate(medium="FILM", title="Drive", creator="Nicolas Winding Refn", external_id="TMDB-DRIVE",
               subjects=["los angeles", "getaway driver"]),
]


@pytest.fixture(autouse=True)
def related_catalog(monkeypatch, mock_external_services):
    def fake_search(catalog):
        async def search(self, query: str) -> list[WorkCreate]:
            return [w.model_copy(deep=True) for w in catalog if query.lower() in w.title.lower()]

        return search

    monkeypatch.setattr(OpenLibraryService, "search", fake_search(BOOKS))
    monkeypatch.setattr(TMDBService, "search", fake_search(FILMS))


async def _log_and_tag(client, headers, title, medium, tag_name, sentiment="POSITIVE"):
    work = (await client.get("/works/search", params={"q": title, "medium": medium})).json()[0]
    interaction = (await client.post("/interactions", json={"work_id": work["id"], "rating": 5}, headers=headers)).json()
    r = await client.post(
        f"/interactions/{interaction['id']}/tags",
        json={"tag_name": tag_name, "sentiment": sentiment, "category": "THEME"},
        headers=headers,
    )
    assert r.status_code == 200


async def test_theme_tag_on_a_book_recommends_related_films(client, auth_headers):
    alice = auth_headers("user_alice")
    for title in ("godfather", "goodfellas", "knives", "paddington"):
        await client.get("/works/search", params={"q": title, "medium": "FILM"})

    await _log_and_tag(client, alice, "blood meridian", "BOOK", "morally grey")

    recs = (await client.get("/recommendations", headers=alice)).json()
    by_title = {rec["work"]["title"]: rec for rec in recs}

    # "morally grey" ~ moral ambiguity ~ mafia (curated family). The broad "Crime" genre that all three
    # crime films share is not a related match, so Knives Out isn't pulled in by it.
    assert set(by_title) == {"The Godfather", "Goodfellas"}
    match = by_title["The Godfather"]["matched_tags"][0]
    assert match["tag_name"] == "mafia" and match["match_type"] == "RELATED"
    assert match["via_tag"] == "morally grey" and match["source_works"] == ["Blood Meridian"]
    assert by_title["The Godfather"]["score"] == 0.5


async def test_cooccurring_theme_tags_link_up_but_places_do_not(client, auth_headers):
    bob = auth_headers("user_bob")
    for title in ("heat", "thief", "ronin", "collateral", "drive"):
        await client.get("/works/search", params={"q": title, "medium": "FILM"})

    await _log_and_tag(client, bob, "heat", "FILM", "heist")
    recs = {rec["work"]["title"]: rec for rec in (await client.get("/recommendations", headers=bob)).json()}

    # Collateral surfaces only through the learned heist ~ "professional criminal" link (3 shared
    # works, Jaccard 3/4). Drive shares only "los angeles", a place, which is never learned.
    assert set(recs) == {"Thief", "Ronin", "Collateral"}
    assert recs["Thief"]["score"] == 1
    assert [m["match_type"] for m in recs["Thief"]["matched_tags"]] == ["EXACT"]  # no double counting
    match = recs["Collateral"]["matched_tags"][0]
    assert (match["tag_name"], match["match_type"], match["via_tag"]) == ("professional criminal", "RELATED", "heist")
    assert recs["Collateral"]["score"] == 0.38  # 0.5 x Jaccard 3/4


async def test_backfill_adds_keywords_to_existing_films(client, session_maker, monkeypatch):
    from app.models.enums import Medium
    from app.services.work_service import WorkService

    await client.get("/works/search", params={"q": "godfather", "medium": "FILM"})
    await client.get("/works/search", params={"q": "paddington", "medium": "FILM"})

    keywords = {"TMDB-GF": ["moral ambiguity", "Mafia", "new york city"], "TMDB-PAD": None}  # None = TMDB down

    async def fake_get_keywords(self, tmdb_id):
        return keywords[tmdb_id]

    monkeypatch.setattr(TMDBService, "get_keywords", fake_get_keywords)

    async with session_maker() as session:
        assert await WorkService(session).backfill_film_keywords() == (1, 1)
    async with session_maker() as session:  # re-running changes nothing
        assert await WorkService(session).backfill_film_keywords() == (0, 1)

    async with session_maker() as session:
        films = await WorkService(session).work_repository.list_by_medium_with_tags(Medium.FILM.value)
    tags = {w.title: sorted(wt.tag.name for wt in w.work_tags) for w in films}
    # "Mafia" is the same tag as the existing "mafia", so it isn't added twice
    assert tags["The Godfather"] == ["Crime", "Drama", "mafia", "moral ambiguity", "new york city"]
    assert tags["Paddington"] == ["Comedy", "Family"]
