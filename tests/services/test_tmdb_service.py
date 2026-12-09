from types import SimpleNamespace

from app.services.tmdb_service import MAX_KEYWORDS_PER_FILM, TMDBService


class FakeClient:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self.body = body or {}
        self.calls = []

    async def get(self, url, params=None):
        self.calls.append((url, params))
        return SimpleNamespace(status_code=self.status_code, json=lambda: self.body)


DOC = {"id": 238, "title": "The Godfather", "genre_ids": [80, 18], "overview": "Family business.", "poster_path": None}
GENRES = {80: "Crime", 18: "Drama"}


async def test_genres_then_keywords_become_subjects_from_one_details_call():
    client = FakeClient(
        body={
            "credits": {"crew": [{"job": "Producer", "name": "Al"}, {"job": "Director", "name": "Francis Ford Coppola"}]},
            "keywords": {"keywords": [{"id": 1, "name": "moral ambiguity"}, {"id": 2, "name": "mafia"}]},
        }
    )

    work = await TMDBService()._map_doc(client, DOC, GENRES)

    assert work.creator == "Francis Ford Coppola"
    assert work.subjects == ["Crime", "Drama", "moral ambiguity", "mafia"]
    assert len(client.calls) == 1
    url, params = client.calls[0]
    assert url.endswith("/movie/238")
    assert params["append_to_response"] == "credits,keywords"


async def test_keywords_are_capped():
    keywords = [{"id": i, "name": f"keyword {i}"} for i in range(MAX_KEYWORDS_PER_FILM + 5)]
    client = FakeClient(body={"credits": {"crew": []}, "keywords": {"keywords": keywords}})

    work = await TMDBService()._map_doc(client, DOC, GENRES)

    assert len(work.subjects) == len(GENRES) + MAX_KEYWORDS_PER_FILM
    assert work.creator == "Unknown"


async def test_failed_details_call_keeps_genres_only():
    work = await TMDBService()._map_doc(FakeClient(status_code=404), DOC, GENRES)

    assert work.subjects == ["Crime", "Drama"]
    assert work.creator == "Unknown"
