import pytest

from app.services.tag_relations import (
    COOCCURRENCE_MAX_STRENGTH,
    can_learn_links,
    FAMILY_STRENGTH,
    cooccurrence_strength,
    curated_strength,
    normalize_tag_key,
)


class TestNormalizeTagKey:
    @pytest.mark.parametrize(
        "variant",
        ["Morally Gray", "morally grey", "  MORALLY-GREY ", "moral greyness", "Morally ambiguous", "Moral Ambiguity"],
    )
    def test_moral_ambiguity_spellings_share_a_key(self, variant):
        assert normalize_tag_key(variant) == normalize_tag_key("moral ambiguity")

    @pytest.mark.parametrize("variant", ["Sci-Fi", "scifi", "Science-Fiction", "science fiction"])
    def test_science_fiction_spellings_share_a_key(self, variant):
        assert normalize_tag_key(variant) == "science fiction"

    def test_plurals_match_singulars(self):
        assert normalize_tag_key("Antiheroes") == normalize_tag_key("antihero")
        assert normalize_tag_key("Mysteries") == normalize_tag_key("mystery")
        assert normalize_tag_key("Vampires") == normalize_tag_key("vampire")

    def test_words_ending_in_s_that_are_not_plurals_are_kept(self):
        assert normalize_tag_key("Politics") == "politics"
        assert normalize_tag_key("Loneliness") == "loneliness"
        assert normalize_tag_key("Chaos") == "chaos"

    def test_es_plurals_match_singulars(self):
        assert normalize_tag_key("Witches") == normalize_tag_key("witch")
        assert normalize_tag_key("Superheroes") == normalize_tag_key("superhero")
        assert normalize_tag_key("Shoes") == "shoe"
        assert normalize_tag_key("Moustaches") == normalize_tag_key("moustache")
        assert normalize_tag_key("Avalanches") == normalize_tag_key("avalanche")

    def test_ampersand_and_punctuation(self):
        assert normalize_tag_key("Sword & Sorcery") == normalize_tag_key("sword and sorcery")


class TestCuratedStrength:
    def test_same_key_is_full_strength(self):
        assert curated_strength("antihero", "antihero") == 1.0

    def test_moral_ambiguity_relates_to_its_family(self):
        theme = normalize_tag_key("moral ambiguity")
        for related in ("antihero", "Mafia", "Film Noir", "corruption", "ethical dilemma"):
            assert curated_strength(theme, normalize_tag_key(related)) == FAMILY_STRENGTH, related

    def test_relation_is_symmetric(self):
        a, b = normalize_tag_key("revenge"), normalize_tag_key("betrayal")
        assert curated_strength(a, b) == curated_strength(b, a) == FAMILY_STRENGTH

    @pytest.mark.parametrize("genre", ["Crime", "Thriller", "Family", "Comedy", "History", "War", "Fiction"])
    def test_broad_genres_are_never_related_only_identical(self, genre):
        key = normalize_tag_key(genre)
        assert curated_strength(key, key) == 1.0
        for other in ("moral ambiguity", "dysfunctional family", "satire", "detective", "soldier"):
            assert curated_strength(normalize_tag_key(other), key) == 0, other

    def test_unrelated_and_unknown_tags_have_no_strength(self):
        assert curated_strength(normalize_tag_key("moral ambiguity"), normalize_tag_key("romantic comedy")) == 0
        assert curated_strength("some unknown tag", "another unknown tag") == 0


class TestCooccurrenceStrength:
    def test_needs_at_least_three_shared_works(self):
        assert cooccurrence_strength(1, 1, 1) == 0
        assert cooccurrence_strength(2, 2, 2) == 0
        assert cooccurrence_strength(3, 3, 3) > 0

    def test_rare_overlap_with_a_common_tag_is_ignored(self):
        # "Fiction" on 100 works shares 3 with a niche tag: Jaccard 3/102
        assert cooccurrence_strength(3, 5, 100) == 0

    def test_strength_scales_with_jaccard_and_is_capped(self):
        assert cooccurrence_strength(4, 5, 5) == pytest.approx(COOCCURRENCE_MAX_STRENGTH * 4 / 6, abs=1e-3)
        assert cooccurrence_strength(5, 5, 5) == COOCCURRENCE_MAX_STRENGTH


class TestCanLearnLinks:
    @pytest.mark.parametrize("tag", ["Los Angeles", "new york city", "1970s", "Berlin, Germany", "Crime", "Drama"])
    def test_places_years_and_broad_genres_are_excluded(self, tag):
        assert not can_learn_links(normalize_tag_key(tag))

    @pytest.mark.parametrize("tag", ["heist", "small town", "american dream", "police state", "island", "revenge"])
    def test_themes_are_allowed_even_with_place_like_words(self, tag):
        assert can_learn_links(normalize_tag_key(tag))
