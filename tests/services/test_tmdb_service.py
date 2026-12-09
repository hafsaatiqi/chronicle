import httpx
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


def _patch_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def client_with_transport(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.services.tmdb_service.httpx.AsyncClient", client_with_transport)


async def test_get_keywords_reads_movie_keywords_and_caps_them(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        names = [{"id": i, "name": f"kw {i}"} for i in range(MAX_KEYWORDS_PER_FILM + 3)]
        return httpx.Response(200, json={"id": 238, "keywords": names})

    _patch_transport(monkeypatch, handler)

    keywords = await TMDBService().get_keywords("238")

    assert seen == ["/3/movie/238/keywords"]
    assert keywords == [f"kw {i}" for i in range(MAX_KEYWORDS_PER_FILM)]


async def test_get_keywords_returns_none_when_tmdb_fails(monkeypatch):
    _patch_transport(monkeypatch, lambda request: httpx.Response(503))

    assert await TMDBService().get_keywords("238") is None


async def test_get_keywords_for_a_film_tmdb_removed_is_empty_not_a_failure(monkeypatch):
    _patch_transport(monkeypatch, lambda request: httpx.Response(404))

    assert await TMDBService().get_keywords("238") == []
