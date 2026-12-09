import httpx

from app.core.config import settings
from app.models.enums import Medium
from app.schemas.work import WorkCreate

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_POSTER_URL = "https://image.tmdb.org/t/p/w300{poster_path}"
# TMDB keywords ("moral ambiguity", "antihero", "revenge") are far more specific than its ~20 genres,
# so they're what lets a user's theme tags match films. Genres still come first.
MAX_KEYWORDS_PER_FILM = 10


class TMDBService:
    async def search(self, query: str) -> list[WorkCreate]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{TMDB_BASE_URL}/search/movie",
                    params={"api_key": settings.tmdb_api_key, "query": query},
                )
                response.raise_for_status()
                docs = response.json().get("results", [])

                genre_map = await self._get_genre_map(client)
                return [await self._map_doc(client, doc, genre_map) for doc in docs if self._is_mappable(doc)]
        except httpx.HTTPError:
            return []

    async def get_keywords(self, tmdb_id: str) -> list[str] | None:
        """Keyword names for one film; [] if TMDB no longer has it; None if TMDB couldn't be reached (retry later)."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{TMDB_BASE_URL}/movie/{tmdb_id}/keywords", params={"api_key": settings.tmdb_api_key}
                )
                if response.status_code == 404:
                    return []  # TMDB no longer has this film; retrying won't help
                response.raise_for_status()
        except httpx.HTTPError:
            return None
        keywords = [kw["name"] for kw in response.json().get("keywords", []) if kw.get("name")]
        return keywords[:MAX_KEYWORDS_PER_FILM]

    def _is_mappable(self, doc: dict) -> bool:
        return doc.get("id") is not None and bool(doc.get("title"))

    async def _get_genre_map(self, client: httpx.AsyncClient) -> dict[int, str]:
        response = await client.get(f"{TMDB_BASE_URL}/genre/movie/list", params={"api_key": settings.tmdb_api_key})
        response.raise_for_status()
        return {genre["id"]: genre["name"] for genre in response.json().get("genres", [])}

    async def _map_doc(self, client: httpx.AsyncClient, doc: dict, genre_map: dict[int, str]) -> WorkCreate:
        tmdb_id = doc["id"]
        poster_path = doc.get("poster_path")
        cover_url = TMDB_POSTER_URL.format(poster_path=poster_path) if poster_path else None
        genres = [genre_map[gid] for gid in doc.get("genre_ids", []) if gid in genre_map]
        director, keywords = await self._get_director_and_keywords(client, tmdb_id)

        return WorkCreate(
            medium=Medium.FILM.value,
            title=doc["title"],
            creator=director or "Unknown",
            external_id=str(tmdb_id),
            synopsis=doc.get("overview") or None,
            cover_url=cover_url,
            subjects=genres + keywords[:MAX_KEYWORDS_PER_FILM],
        )

    async def _get_director_and_keywords(self, client: httpx.AsyncClient, tmdb_id: int) -> tuple[str | None, list[str]]:
        """One details call returns both credits and keywords, so keywords cost no extra request."""
        response = await client.get(
            f"{TMDB_BASE_URL}/movie/{tmdb_id}",
            params={"api_key": settings.tmdb_api_key, "append_to_response": "credits,keywords"},
        )
        if response.status_code != 200:
            return None, []
        body = response.json()
        director = next(
            (member for member in (body.get("credits") or {}).get("crew", []) if member.get("job") == "Director"),
            None,
        )
        keywords = [kw["name"] for kw in (body.get("keywords") or {}).get("keywords", []) if kw.get("name")]
        return (director.get("name") if director else None), keywords
