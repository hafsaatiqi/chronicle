import pytest
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.models.tag import Tag
from app.models.work import Work
from app.models.work_tag import WorkTag
from app.services.recommendation_service import RecommendationService


class FakeRecommendationRepository:
    def __init__(self, interacted_ids=None, tag_rows=None, candidates=None, cooccurrence_rows=None):
        self.interacted_ids = interacted_ids or set()
        self.tag_rows = tag_rows or []
        self.candidates = candidates or []
        self.cooccurrence_rows = cooccurrence_rows or []
        self.cooccurrence_requested_for = None

    async def get_user_interacted_work_ids(self, user_id):
        return self.interacted_ids

    async def get_user_tag_sentiment_rows(self, user_id):
        return self.tag_rows

    async def get_candidate_works(self, exclude_work_ids):
        return self.candidates

    async def get_tag_cooccurrence(self, tag_ids):
        self.cooccurrence_requested_for = set(tag_ids)
        return self.cooccurrence_rows


def make_tag(name: str) -> Tag:
    return Tag(id=uuid.uuid4(), name=name, category="GENRE")


def make_work_tag(tag: Tag) -> WorkTag:
    work_tag = WorkTag(work_id=uuid.uuid4(), tag_id=tag.id)
    work_tag.tag = tag
    return work_tag


def make_work(title: str, work_tags: list[WorkTag], medium: str = "BOOK") -> Work:
    work = Work(
        id=uuid.uuid4(),
        medium=medium,
        title=title,
        creator="Someone",
        external_id=str(uuid.uuid4()),
        synopsis=None,
        cover_url=None,
    )
    work.work_tags = work_tags
    return work


def make_service(**repo_kwargs) -> RecommendationService:
    service = RecommendationService(db=MagicMock())
    service.repository = FakeRecommendationRepository(**repo_kwargs)
    return service


FAKE_USER = SimpleNamespace(id=uuid.uuid4())


async def test_cold_start_user_with_no_tags_gets_no_recommendations():
    tag = make_tag("Science Fiction")
    candidate = make_work("Dune", [make_work_tag(tag)])
    service = make_service(tag_rows=[], candidates=[candidate])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs == []


async def test_net_positive_tag_match_is_recommended_with_explanation():
    tag = make_tag("Science Fiction")
    candidate = make_work("Project Hail Mary", [make_work_tag(tag)])
    service = make_service(
        tag_rows=[(tag.id, tag.name, "POSITIVE", "Dune")],
        candidates=[candidate],
    )

    recs = await service.get_recommendations(FAKE_USER)

    assert len(recs) == 1
    assert recs[0].work.title == "Project Hail Mary"
    assert recs[0].score == 1
    assert len(recs[0].matched_tags) == 1
    matched = recs[0].matched_tags[0]
    assert matched.tag_name == "Science Fiction"
    assert matched.sentiment == "POSITIVE"
    assert matched.weight == 1
    assert matched.source_works == ["Dune"]


async def test_net_zero_tag_match_is_excluded():
    tag = make_tag("Slow Burn")
    candidate = make_work("Children of Dune", [make_work_tag(tag)])
    service = make_service(
        tag_rows=[
            (tag.id, tag.name, "POSITIVE", "Dune Messiah"),
            (tag.id, tag.name, "NEGATIVE", "Dune"),
        ],
        candidates=[candidate],
    )

    recs = await service.get_recommendations(FAKE_USER)

    assert recs == []


async def test_net_negative_tag_match_is_excluded():
    tag = make_tag("Slow Burn")
    candidate = make_work("Children of Dune", [make_work_tag(tag)])
    service = make_service(
        tag_rows=[(tag.id, tag.name, "NEGATIVE", "Dune")],
        candidates=[candidate],
    )

    recs = await service.get_recommendations(FAKE_USER)

    assert recs == []


async def test_results_are_sorted_by_score_and_respect_limit():
    strong_tag = make_tag("Epic Scope")
    second_tag = make_tag("Space Politics")
    weak_tag = make_tag("Slow Burn")

    high_score_work = make_work("High Score", [make_work_tag(strong_tag), make_work_tag(second_tag)])
    low_score_work = make_work("Low Score", [make_work_tag(weak_tag)])

    service = make_service(
        tag_rows=[
            (strong_tag.id, strong_tag.name, "POSITIVE", "Source A"),
            (second_tag.id, second_tag.name, "POSITIVE", "Source A"),
            (weak_tag.id, weak_tag.name, "POSITIVE", "Source B"),
        ],
        candidates=[low_score_work, high_score_work],
    )

    recs = await service.get_recommendations(FAKE_USER, limit=1)

    assert len(recs) == 1
    assert recs[0].work.title == "High Score"
    assert recs[0].score == 2


async def test_matched_tags_within_a_work_are_sorted_by_weight_descending():
    strong_tag = make_tag("Epic Scope")
    weak_tag = make_tag("Minor Theme")
    candidate = make_work("Mixed Signals", [make_work_tag(weak_tag), make_work_tag(strong_tag)])

    service = make_service(
        tag_rows=[
            (strong_tag.id, strong_tag.name, "POSITIVE", "Source A"),
            (strong_tag.id, strong_tag.name, "POSITIVE", "Source B"),
            (weak_tag.id, weak_tag.name, "POSITIVE", "Source C"),
        ],
        candidates=[candidate],
    )

    recs = await service.get_recommendations(FAKE_USER)

    assert [m.tag_name for m in recs[0].matched_tags] == ["Epic Scope", "Minor Theme"]


async def test_cold_start_with_no_candidate_works_returns_empty_list():
    tag = make_tag("Science Fiction")
    service = make_service(tag_rows=[(tag.id, tag.name, "POSITIVE", "Dune")], candidates=[])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs == []


# --------------------------------------------------------------------------- related-tag matching


async def test_exact_match_is_marked_exact_with_no_via_tag():
    tag = make_tag("Science Fiction")
    service = make_service(tag_rows=[(tag.id, tag.name, "POSITIVE", "Dune")], candidates=[make_work("Alien", [make_work_tag(tag)])])

    match = (await service.get_recommendations(FAKE_USER))[0].matched_tags[0]

    assert match.match_type == "EXACT"
    assert match.via_tag is None


async def test_spelling_variant_counts_as_exact_match_across_tag_rows():
    user_tag = make_tag("Morally Gray")
    catalog_tag = make_tag("moral ambiguity")
    film = make_work("No Country for Old Men", [make_work_tag(catalog_tag)], medium="FILM")
    service = make_service(tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Blood Meridian")], candidates=[film])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs[0].score == 1
    match = recs[0].matched_tags[0]
    assert match.match_type == "EXACT"
    assert match.tag_name == "moral ambiguity"
    assert match.via_tag == "Morally Gray"


async def test_user_theme_reaches_related_catalog_tags_across_media():
    user_tag = make_tag("moral ambiguity")
    film = make_work("The Godfather", [make_work_tag(make_tag("Mafia")), make_work_tag(make_tag("Drama"))], medium="FILM")
    book = make_work("The Talented Mr. Ripley", [make_work_tag(make_tag("Antiheroes"))], medium="BOOK")
    unrelated = make_work("Paddington", [make_work_tag(make_tag("Family Comedy"))], medium="FILM")
    service = make_service(
        tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Breaking Bad")],
        candidates=[film, book, unrelated],
    )

    recs = await service.get_recommendations(FAKE_USER)
    by_title = {r.work.title: r for r in recs}

    assert set(by_title) == {"The Godfather", "The Talented Mr. Ripley"}
    godfather = by_title["The Godfather"]
    assert godfather.score == 0.5
    match = godfather.matched_tags[0]
    assert (match.tag_name, match.match_type, match.via_tag) == ("Mafia", "RELATED", "moral ambiguity")
    assert match.source_works == ["Breaking Bad"]


async def test_exact_match_outranks_related_match():
    user_tag = make_tag("antihero")
    exact = make_work("Exact", [make_work_tag(user_tag)])
    related = make_work("Related", [make_work_tag(make_tag("Film Noir"))])
    service = make_service(tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Source")], candidates=[related, exact])

    recs = await service.get_recommendations(FAKE_USER)

    assert [r.work.title for r in recs] == ["Exact", "Related"]
    assert [r.score for r in recs] == [1, 0.5]


async def test_one_preference_adds_only_its_best_related_tag_per_work():
    user_tag = make_tag("supernatural")
    stuffed = make_work(
        "Stuffed",
        [make_work_tag(make_tag(n)) for n in ("Ghost", "Vampire", "Zombie", "Haunted House", "Gothic")],
    )
    service = make_service(tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Source")], candidates=[stuffed])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs[0].score == 0.5
    assert len(recs[0].matched_tags) == 1


async def test_preference_that_matched_exactly_adds_no_related_bonus():
    user_tag = make_tag("Crime")
    work = make_work("Heat", [make_work_tag(user_tag), make_work_tag(make_tag("Heist"))])
    service = make_service(tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Source")], candidates=[work])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs[0].score == 1
    assert [m.match_type for m in recs[0].matched_tags] == ["EXACT"]


async def test_disliked_theme_penalizes_related_tags():
    liked = make_tag("Science Fiction")
    disliked = make_tag("body horror")
    work = make_work("The Fly", [make_work_tag(liked), make_work_tag(make_tag("Monster"))])
    clean = make_work("Arrival", [make_work_tag(liked)])
    service = make_service(
        tag_rows=[(liked.id, liked.name, "POSITIVE", "Dune"), (disliked.id, disliked.name, "NEGATIVE", "Alien")],
        candidates=[work, clean],
    )

    recs = await service.get_recommendations(FAKE_USER)
    by_title = {r.work.title: r for r in recs}

    assert by_title["Arrival"].score == 1
    assert by_title["The Fly"].score == 0.5
    negative = [m for m in by_title["The Fly"].matched_tags if m.sentiment == "NEGATIVE"][0]
    assert (negative.tag_name, negative.weight, negative.via_tag) == ("Monster", -0.5, "body horror")


async def test_cooccurring_catalog_tags_are_related():
    user_tag = make_tag("Space Western")
    candidate = make_work("Firefly", [make_work_tag(make_tag("Frontier"))])
    service = make_service(
        tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Cowboy Bebop")],
        candidates=[candidate],
        # 4 works share both tags; each tag is on 5 works -> Jaccard 4/6
        cooccurrence_rows=[(user_tag.id, "Frontier", 4, 5, 5)],
    )

    recs = await service.get_recommendations(FAKE_USER)

    assert service.repository.cooccurrence_requested_for == {user_tag.id}
    assert recs[0].score == 0.33
    assert recs[0].matched_tags[0].match_type == "RELATED"


async def test_weak_cooccurrence_is_ignored():
    user_tag = make_tag("Space Western")
    candidate = make_work("Firefly", [make_work_tag(make_tag("Frontier"))])
    service = make_service(
        tag_rows=[(user_tag.id, user_tag.name, "POSITIVE", "Cowboy Bebop")],
        candidates=[candidate],
        cooccurrence_rows=[(user_tag.id, "Frontier", 1, 1, 1)],  # one shared work isn't evidence
    )

    assert await service.get_recommendations(FAKE_USER) == []


# --------------------------------------------------------------------------- review regressions


async def test_one_related_work_tag_is_claimed_by_only_one_preference():
    # Five mystery-family preferences used to each claim the same related tag: 5 x 0.5 = 2.5,
    # which beat a work with two true matches (2.0).
    prefs = [make_tag(n) for n in ("detective", "murder", "police", "investigation", "whodunit")]
    one_related = make_work("Related Only", [make_work_tag(make_tag("Serial Killer"))])
    two_exact = make_work("Two Exact", [make_work_tag(prefs[0]), make_work_tag(prefs[1])])
    service = make_service(
        tag_rows=[(t.id, t.name, "POSITIVE", "Source") for t in prefs],
        candidates=[one_related, two_exact],
    )

    recs = await service.get_recommendations(FAKE_USER)

    assert [r.work.title for r in recs] == ["Two Exact", "Related Only"]
    related = recs[1]
    assert related.score == 0.5
    assert [m.tag_name for m in related.matched_tags] == ["Serial Killer"]


async def test_related_matches_pair_preferences_and_work_tags_one_to_one():
    prefs = [make_tag("ghost"), make_tag("vampire")]
    work = make_work("Two Related", [make_work_tag(make_tag("Zombie")), make_work_tag(make_tag("Gothic"))])
    service = make_service(tag_rows=[(t.id, t.name, "POSITIVE", "Source") for t in prefs], candidates=[work])

    recs = await service.get_recommendations(FAKE_USER)

    # two distinct preferences, two distinct related tags: both count, each once
    assert recs[0].score == 1.0
    assert sorted(m.tag_name for m in recs[0].matched_tags) == ["Gothic", "Zombie"]
    assert sorted(m.via_tag for m in recs[0].matched_tags) == ["ghost", "vampire"]


async def test_spelling_variants_on_one_work_count_once():
    pref = make_tag("Mystery")
    book = make_work(
        "Variant Pile",
        [make_work_tag(make_tag(n)) for n in ("Mystery", "Mysteries", "Mystery fiction", "Detective and mystery stories")],
    )
    service = make_service(tag_rows=[(pref.id, pref.name, "POSITIVE", "Source")], candidates=[book])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs[0].score == 1
    assert len(recs[0].matched_tags) == 1


async def test_broad_genre_tags_only_match_exactly():
    pref = make_tag("dysfunctional family")
    kids_film = make_work("Paddington", [make_work_tag(make_tag("Family")), make_work_tag(make_tag("Comedy"))])
    service = make_service(tag_rows=[(pref.id, pref.name, "POSITIVE", "Source")], candidates=[kids_film])

    assert await service.get_recommendations(FAKE_USER) == []


async def test_places_and_broad_genres_are_not_learned_as_links():
    pref = make_tag("heist")
    la_film = make_work("Drive", [make_work_tag(make_tag("Los Angeles"))])
    crime_film = make_work("Generic", [make_work_tag(make_tag("Crime"))])
    service = make_service(
        tag_rows=[(pref.id, pref.name, "POSITIVE", "Heat")],
        candidates=[la_film, crime_film],
        cooccurrence_rows=[(pref.id, "Los Angeles", 5, 5, 6), (pref.id, "Crime", 5, 5, 6)],
    )

    assert await service.get_recommendations(FAKE_USER) == []


async def test_broad_preference_skips_the_cooccurrence_query():
    pref = make_tag("Drama")
    service = make_service(tag_rows=[(pref.id, pref.name, "POSITIVE", "Source")], candidates=[])

    await service.get_recommendations(FAKE_USER)

    assert service.repository.cooccurrence_requested_for is None


@pytest.mark.parametrize("dislike_first", [True, False])
async def test_tied_like_and_dislike_on_one_related_tag_resolve_the_same_way_in_any_order(dislike_first):
    # "revenge" (liked) and "vigilante" (disliked) are both 0.5-related to "vengeance". The result used
    # to depend on row order (+0.5 or -0.5); the dislike now always wins the tie.
    liked, disliked = make_tag("revenge"), make_tag("vigilante")
    rows = [(liked.id, liked.name, "POSITIVE", "Kill Bill"), (disliked.id, disliked.name, "NEGATIVE", "Death Wish")]
    if dislike_first:
        rows.reverse()
    anchor = make_tag("Space Opera")
    rows.append((anchor.id, anchor.name, "POSITIVE", "Dune"))
    film = make_work("Vengeance Film", [make_work_tag(anchor), make_work_tag(make_tag("Vengeance"))])
    service = make_service(tag_rows=rows, candidates=[film])

    recs = await service.get_recommendations(FAKE_USER)

    assert recs[0].score == 0.5  # 1 (exact) - 0.5 (disliked related)
    related = [m for m in recs[0].matched_tags if m.match_type == "RELATED"]
    assert [(m.tag_name, m.via_tag, m.weight) for m in related] == [("Vengeance", "vigilante", -0.5)]
