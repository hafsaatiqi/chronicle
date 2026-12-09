import uuid
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MatchType, Sentiment
from app.models.user import User
from app.models.work import Work
from app.repositories.recommendation_repository import RecommendationRepository
from app.schemas.recommendation import MatchedTag, RecommendationResponse
from app.schemas.work import WorkResponse
from app.services.tag_relations import cooccurrence_strength, curated_strength, normalize_tag_key

_DEFAULT_LIMIT = 10


@dataclass
class _Preference:
    """One of the user's tags, merged across spellings ("morally grey" + "Morally Gray")."""

    name: str
    weight: int = 0
    tag_ids: set[uuid.UUID] = field(default_factory=set)
    source_works: list[str] = field(default_factory=list)


class RecommendationService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repository = RecommendationRepository(db)

    async def get_recommendations(self, user: User, limit: int = _DEFAULT_LIMIT) -> list[RecommendationResponse]:
        interacted_work_ids = await self.repository.get_user_interacted_work_ids(user.id)
        preferences = self._build_preferences(await self.repository.get_user_tag_sentiment_rows(user.id))
        if not preferences:
            return []

        learned_links = await self._learned_links(preferences)
        candidates = await self.repository.get_candidate_works(interacted_work_ids)

        scored: list[RecommendationResponse] = []
        for work in candidates:
            score, matched = self._score_work(work, preferences, learned_links)
            # Net-negative or neutral matches aren't worth recommending, so they're
            # dropped here rather than relying on sort order + limit to hide them.
            if score <= 0:
                continue
            matched.sort(key=lambda m: abs(m.weight), reverse=True)
            scored.append(
                RecommendationResponse(
                    work=WorkResponse.model_validate(work), score=round(score, 2), matched_tags=matched
                )
            )

        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:limit]

    @staticmethod
    def _build_preferences(tag_rows: list[tuple]) -> dict[str, _Preference]:
        preferences: dict[str, _Preference] = {}
        for tag_id, tag_name, sentiment, source_title in tag_rows:
            key = normalize_tag_key(tag_name)
            pref = preferences.setdefault(key, _Preference(name=tag_name))
            pref.weight += 1 if sentiment == Sentiment.POSITIVE.value else -1
            pref.tag_ids.add(tag_id)
            pref.source_works.append(source_title)
        return {key: pref for key, pref in preferences.items() if pref.weight != 0}

    async def _learned_links(self, preferences: dict[str, _Preference]) -> dict[tuple[str, str], float]:
        """(preference key, catalog tag key) -> strength, from tags that keep appearing on the same works."""
        key_by_tag_id = {tag_id: key for key, pref in preferences.items() for tag_id in pref.tag_ids}
        links: dict[tuple[str, str], float] = {}
        rows = await self.repository.get_tag_cooccurrence(set(key_by_tag_id))
        for tag_id, other_name, shared, works_with_tag, works_with_other in rows:
            strength = cooccurrence_strength(shared, works_with_tag, works_with_other)
            if strength <= 0:
                continue
            pair = (key_by_tag_id[tag_id], normalize_tag_key(other_name))
            links[pair] = max(links.get(pair, 0.0), strength)
        return links

    @staticmethod
    def _score_work(
        work: Work,
        preferences: dict[str, _Preference],
        learned_links: dict[tuple[str, str], float],
    ) -> tuple[float, list[MatchedTag]]:
        score = 0.0
        matched: list[MatchedTag] = []
        work_tags = [(normalize_tag_key(wt.tag.name), wt.tag.name) for wt in work.work_tags]

        # Exact matches count in full, once per work tag, exactly as before.
        exact_keys: set[str] = set()
        for key, name in work_tags:
            pref = preferences.get(key)
            if pref is None:
                continue
            exact_keys.add(key)
            score += pref.weight
            matched.append(_matched_tag(name, pref, pref.weight, MatchType.EXACT))

        # Related matches: each preference that didn't match exactly adds its single best related
        # tag on this work, so a work stuffed with near-synonyms can't outscore a true match.
        for pref_key, pref in preferences.items():
            if pref_key in exact_keys:
                continue
            best_strength, best_name = 0.0, None
            for key, name in work_tags:
                if key in exact_keys:
                    continue
                strength = max(curated_strength(pref_key, key), learned_links.get((pref_key, key), 0.0))
                if strength > best_strength:
                    best_strength, best_name = strength, name
            if best_name is None:
                continue
            contribution = round(pref.weight * best_strength, 2)
            score += contribution
            matched.append(_matched_tag(best_name, pref, contribution, MatchType.RELATED))

        return score, matched


def _matched_tag(work_tag_name: str, pref: _Preference, weight: float, match_type: MatchType) -> MatchedTag:
    return MatchedTag(
        tag_name=work_tag_name,
        sentiment=Sentiment.POSITIVE.value if weight > 0 else Sentiment.NEGATIVE.value,
        weight=weight,
        source_works=pref.source_works,
        match_type=match_type.value,
        via_tag=pref.name if pref.name.strip().lower() != work_tag_name.strip().lower() else None,
    )
