import pytest

from app.services.tag_relations import (
    COOCCURRENCE_MAX_STRENGTH,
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

    def test_ampersand_and_punctuation(self):
        assert normalize_tag_key("Sword & Sorcery") == normalize_tag_key("sword and sorcery")


class TestCuratedStrength:
    def test_same_key_is_full_strength(self):
        assert curated_strength("antihero", "antihero") == 1.0

    def test_moral_ambiguity_relates_to_its_family(self):
        theme = normalize_tag_key("moral ambiguity")
        for related in ("antihero", "Crime", "Film Noir", "corruption", "ethical dilemma"):
            assert curated_strength(theme, normalize_tag_key(related)) == FAMILY_STRENGTH, related

    def test_relation_is_symmetric(self):
        a, b = normalize_tag_key("revenge"), normalize_tag_key("betrayal")
        assert curated_strength(a, b) == curated_strength(b, a) == FAMILY_STRENGTH

    def test_unrelated_and_unknown_tags_have_no_strength(self):
        assert curated_strength(normalize_tag_key("moral ambiguity"), normalize_tag_key("romantic comedy")) == 0
        assert curated_strength("some unknown tag", "another unknown tag") == 0


class TestCooccurrenceStrength:
    def test_needs_more_than_one_shared_work(self):
        assert cooccurrence_strength(1, 1, 1) == 0

    def test_rare_overlap_with_a_common_tag_is_ignored(self):
        # "Fiction" on 100 works shares 3 with a niche tag: Jaccard 3/102
        assert cooccurrence_strength(3, 5, 100) == 0

    def test_strength_scales_with_jaccard_and_is_capped(self):
        assert cooccurrence_strength(4, 5, 5) == pytest.approx(COOCCURRENCE_MAX_STRENGTH * 4 / 6, abs=1e-3)
        assert cooccurrence_strength(5, 5, 5) == COOCCURRENCE_MAX_STRENGTH
