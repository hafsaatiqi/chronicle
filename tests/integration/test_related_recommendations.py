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
    WorkCreate(medium="FILM", title="Casino", creator="Scorsese", external_id="TMDB-CAS",
               subjects=["mafia", "las vegas"]),
    WorkCreate(medium="FILM", title="Paddington", creator="Paul King", external_id="TMDB-PAD",
               subjects=["Family", "Comedy"]),
    WorkCreate(medium="FILM", title="Heat", creator="Michael Mann", external_id="TMDB-HEAT",
               subjects=["heist", "los angeles"]),
    WorkCreate(medium="FILM", title="Thief", creator="Michael Mann", external_id="TMDB-THIEF",
               subjects=["heist", "los angeles"]),
    WorkCreate(medium="FILM", title="Collateral", creator="Michael Mann", external_id="TMDB-COLL",
               subjects=["los angeles", "taxi"]),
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
    for title in ("godfather", "goodfellas", "casino", "paddington"):
        await client.get("/works/search", params={"q": title, "medium": "FILM"})

    await _log_and_tag(client, alice, "blood meridian", "BOOK", "morally grey")

    recs = (await client.get("/recommendations", headers=alice)).json()
    by_title = {rec["work"]["title"]: rec for rec in recs}

    # "morally grey" ~ moral ambiguity ~ crime (curated family); Casino and Paddington share nothing with it
    assert set(by_title) == {"The Godfather", "Goodfellas"}
    match = by_title["The Godfather"]["matched_tags"][0]
    assert match["tag_name"] == "Crime" and match["match_type"] == "RELATED"
    assert match["via_tag"] == "morally grey" and match["source_works"] == ["Blood Meridian"]
    assert by_title["The Godfather"]["score"] == 0.5


async def test_cooccurring_catalog_tags_link_up(client, auth_headers):
    bob = auth_headers("user_bob")
    for title in ("heat", "thief", "collateral", "paddington"):
        await client.get("/works/search", params={"q": title, "medium": "FILM"})

    # "heist" and "los angeles" share 2 works (Heat, Thief) and aren't in any curated family, so
    # the only way Collateral can surface is the link learned from the catalog.
    await _log_and_tag(client, bob, "heat", "FILM", "heist")
    recs = {rec["work"]["title"]: rec for rec in (await client.get("/recommendations", headers=bob)).json()}

    assert set(recs) == {"Thief", "Collateral"}
    assert recs["Thief"]["score"] == 1
    assert [m["match_type"] for m in recs["Thief"]["matched_tags"]] == ["EXACT"]  # no double counting
    match = recs["Collateral"]["matched_tags"][0]
    assert (match["tag_name"], match["match_type"], match["via_tag"]) == ("los angeles", "RELATED", "heist")
    assert recs["Collateral"]["score"] == 0.33  # 0.5 x Jaccard 2/3
