"""How tags relate to each other, so recommendations can match related tags and not only identical ones.

Three layers, strongest first:
1. Normalization: "Morally Gray", "morally grey" and "moral ambiguity" collapse to one key and count
   as the same tag (an exact match).
2. Theme families: a curated map of themes that belong together across media, e.g. "moral ambiguity"
   ~ "antihero" ~ "noir". Two tags in the same family are related with FAMILY_STRENGTH.
3. Co-occurrence: catalog tags that keep appearing on the same works are related too. That part is
   learned from the catalog by RecommendationRepository / RecommendationService; this module only
   holds the scoring rule for it, and which tags may take part (no places, years or broad genres).

Broad genre tags ("Crime", "Family", "Thriller": whole TMDB genres, "Fiction") only ever match
exactly. A related match on one of them would fire on a large part of the catalog.

Everything here is pure and synchronous, so it's cheap to unit test and to extend: add a family or
an alias below and it takes effect on the next request, with no migration.
"""
import re

# A related (non-identical) match is worth at most this much of an exact match.
FAMILY_STRENGTH = 0.5
COOCCURRENCE_MAX_STRENGTH = 0.5
# Co-occurrence is noisy on a small catalog, so a pair needs real support before it counts.
COOCCURRENCE_MIN_SHARED_WORKS = 3
COOCCURRENCE_MIN_JACCARD = 0.25

# Tags so broad that "related to X" means little: TMDB's movie genres and catch-all book subjects.
_BROAD_TAGS_RAW = [
    "action", "adventure", "animation", "comedy", "crime", "documentary", "drama", "family", "fantasy",
    "history", "horror", "music", "mystery", "romance", "science fiction", "tv movie", "thriller", "war",
    "western", "fiction", "literature", "novel", "general", "juvenile fiction", "young adult fiction",
]

# Settings say little about taste, but TMDB keywords are full of them, so they'd swamp learned links.
_PLACE_WORDS = {
    # Specific places only. Generic words ("town", "island", "state") and nationality adjectives
    # ("american dream", "police state", "small town") are themes too, so they aren't listed.
    "city", "county", "usa", "uk", "england", "britain", "europe", "france", "paris", "london",
    "germany", "berlin", "italy", "rome", "spain", "japan", "tokyo", "china", "india", "russia",
    "moscow", "mexico", "canada", "australia", "ireland", "scotland", "africa", "asia", "new york",
    "los angeles", "san francisco", "chicago", "boston", "las vegas", "miami", "texas", "california",
    "florida", "new jersey", "new orleans", "seattle", "washington dc", "hollywood", "manhattan",
    "brooklyn", "hong kong", "korea", "seoul", "vietnam", "egypt", "israel", "jerusalem", "greece",
    "sweden", "norway", "denmark", "poland", "brazil", "argentina", "venice", "amsterdam",
}

_SPELLING_VARIANTS = {
    "gray": "grey",
    "colour": "color",
    "humour": "humor",
    "behaviour": "behavior",
    "favourite": "favorite",
}

# Words that end in "s" but aren't plurals; left alone by singularization.
_NOT_PLURAL = {
    "series", "species", "news", "politics", "ethics", "physics", "economics", "mathematics",
    "chaos", "christmas", "loss", "boss", "illness", "madness", "darkness", "loneliness",
    "happiness", "consciousness", "witness", "wilderness",
}

# Plurals ending in "es" whose singular keeps the "e".
_ES_KEEPS_E = {
    "shoes", "canoes", "toes", "foes", "axes", "aches", "headaches", "caches", "niches", "moustaches",
    "mustaches", "avalanches", "cliches", "psyches", "quiches", "attaches", "panaches",
}

# Raw spellings that mean the same thing as a canonical tag. Keys and values are normalized at load.
_ALIASES_RAW = {
    "moral ambiguity": [
        "morally grey", "morally gray", "moral greyness", "morally ambiguous", "grey morality",
        "gray morality", "moral grey area", "morally complex", "moral complexity", "morally grey characters",
    ],
    "science fiction": ["sci-fi", "scifi", "sf", "science-fiction", "science fiction & fantasy"],
    "antihero": ["anti-hero", "anti hero", "antiheroes", "anti-heroine", "antiheroine"],
    "coming of age": ["coming-of-age", "bildungsroman", "coming of age story"],
    "romantic comedy": ["romcom", "rom-com", "rom com"],
    "dystopia": ["dystopian", "dystopian fiction", "dystopian future"],
    "post apocalyptic": ["post-apocalyptic", "post-apocalypse", "postapocalyptic"],
    "found family": ["chosen family", "found-family"],
    "artificial intelligence": ["ai", "a.i."],
    "mystery": ["mysteries", "mystery fiction", "detective and mystery stories"],
    "whodunit": ["whodunnit"],
    "slow burn": ["slow-burn", "slowburn"],
    "enemies to lovers": ["enemies-to-lovers", "enemies 2 lovers"],
    "dark comedy": ["black comedy", "dark humor", "dark humour", "black humor"],
}

# Themes that belong together, across books, films and anything added later. A tag can sit in
# several families (e.g. "vigilante" is both a moral-ambiguity theme and a revenge theme). Broad
# genre tags are left out on purpose: they only match exactly (see _BROAD_TAGS_RAW).
_THEME_FAMILIES_RAW: dict[str, list[str]] = {
    "moral ambiguity": [
        "moral ambiguity", "antihero", "ethical dilemma", "moral dilemma", "corruption", "good and evil",
        "morality", "noir", "film noir", "neo noir", "vigilante", "guilt", "villain protagonist", "mafia",
        "organized crime", "gangster", "crime boss",
    ],
    "revenge": ["revenge", "vengeance", "vigilante", "betrayal", "retribution", "vendetta"],
    "redemption": ["redemption", "guilt", "forgiveness", "atonement", "second chance"],
    "dystopia": [
        "dystopia", "totalitarianism", "surveillance", "authoritarianism", "post apocalyptic", "rebellion",
        "oppression", "political fiction", "utopia",
    ],
    "found family": ["found family", "friendship", "loyalty", "ensemble cast", "brotherhood", "sisterhood"],
    "coming of age": ["coming of age", "adolescence", "teenager", "growing up", "high school", "first love"],
    "grief": ["grief", "loss", "death", "mourning", "bereavement", "loneliness", "death of a loved one"],
    "identity": [
        "identity", "self discovery", "alienation", "loneliness", "memory", "amnesia", "double life",
    ],
    "existentialism": [
        "existentialism", "philosophy", "meaning of life", "absurdism", "nihilism", "mortality",
    ],
    "power": [
        "power", "politics", "ambition", "political intrigue", "conspiracy", "court intrigue", "empire",
        "power struggle",
    ],
    "war": ["world war ii", "world war i", "soldier", "military", "battle", "genocide", "anti war"],
    "mystery": [
        "detective", "murder", "investigation", "whodunit", "police", "serial killer", "suspense",
        "private investigator",
    ],
    "horror": [
        "supernatural", "ghost", "haunted house", "monster", "body horror", "gothic", "vampire", "zombie",
        "occult", "dread", "creature feature",
    ],
    "science fiction": [
        "space", "space opera", "alien", "extraterrestrial", "artificial intelligence", "robot",
        "time travel", "cyberpunk", "dystopia", "space travel",
    ],
    "fantasy": [
        "magic", "dragon", "epic fantasy", "sword and sorcery", "mythology", "fairy tale", "wizard",
        "quest", "high fantasy",
    ],
    "romance": [
        "love", "love story", "romantic comedy", "relationship", "marriage", "forbidden love",
        "enemies to lovers", "slow burn", "love triangle",
    ],
    "family": [
        "family drama", "parent child relationship", "sibling", "mother daughter relationship",
        "father son relationship", "generational trauma", "inheritance", "dysfunctional family",
    ],
    "trauma": ["trauma", "abuse", "mental illness", "ptsd", "addiction", "depression", "healing", "grief"],
    "social class": [
        "social class", "poverty", "wealth", "inequality", "class difference", "capitalism", "rich vs poor",
    ],
    "survival": ["survival", "wilderness", "post apocalyptic", "disaster", "stranded", "isolation"],
    "adventure": ["quest", "journey", "exploration", "road trip", "treasure hunt"],
    "satire": ["satire", "dark comedy", "parody", "social commentary", "political satire", "humor"],
    "heist": ["heist", "con artist", "robbery", "caper", "bank robbery"],
    "psychological": [
        "psychological thriller", "psychological", "obsession", "madness", "paranoia", "manipulation",
        "unreliable narrator", "mind game",
    ],
    "technology": [
        "artificial intelligence", "technology", "robot", "virtual reality", "cyberpunk", "transhumanism",
        "hacker", "dystopia",
    ],
    "historical": ["historical fiction", "period piece", "historical", "victorian era", "regency"],
    "colonialism": ["colonialism", "imperialism", "empire", "slavery", "racism", "oppression"],
    "justice": [
        "justice", "injustice", "law", "courtroom", "legal thriller", "wrongful conviction", "lawyer",
    ],
}


def _singularize(word: str) -> str:
    if word in _NOT_PLURAL or len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    # witches -> witch, foxes -> fox, superheroes -> superhero
    if word.endswith(("ches", "shes", "xes", "sses", "zzes", "oes")) and word not in _ES_KEEPS_E:
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _normalize_form(name: str) -> str:
    key = name.strip().lower()
    key = re.sub(r"[-_/]+", " ", key)
    key = key.replace("&", " and ")
    key = re.sub(r"[^\w\s]", "", key)
    words = [_singularize(_SPELLING_VARIANTS.get(word, word)) for word in key.split()]
    return " ".join(words)


_ALIASES: dict[str, str] = {
    _normalize_form(alias): _normalize_form(canonical)
    for canonical, aliases in _ALIASES_RAW.items()
    for alias in aliases
}


def normalize_tag_key(name: str) -> str:
    """The comparison key for a tag name. Tags with the same key are the same tag for recommendations."""
    form = _normalize_form(name)
    return _ALIASES.get(form, form)


_FAMILIES_BY_KEY: dict[str, frozenset[str]] = {}
for _family, _members in _THEME_FAMILIES_RAW.items():
    for _member in _members:
        _key = normalize_tag_key(_member)
        _FAMILIES_BY_KEY[_key] = _FAMILIES_BY_KEY.get(_key, frozenset()) | {_family}


_BROAD_KEYS = frozenset(normalize_tag_key(t) for t in _BROAD_TAGS_RAW)
_PLACE_KEYS = frozenset(normalize_tag_key(t) for t in _PLACE_WORDS)


def is_broad_tag(key: str) -> bool:
    return key in _BROAD_KEYS


def is_place_tag(key: str) -> bool:
    """A setting rather than a theme: "los angeles", "new york city", "1970s paris", "small town texas"."""
    if any(char.isdigit() for char in key):
        return True
    words = key.split()
    # every 1- and 2-word span, so "new york city" hits "new york" and "berlin germany" hits both
    spans = set(words) | {" ".join(words[i : i + 2]) for i in range(len(words) - 1)}
    return bool(spans & _PLACE_KEYS)


def can_learn_links(key: str) -> bool:
    """Whether a tag may take part in co-occurrence links (on either side)."""
    return not is_broad_tag(key) and not is_place_tag(key)


def curated_strength(key_a: str, key_b: str) -> float:
    """1.0 for the same tag, FAMILY_STRENGTH for tags in a shared theme family, else 0.
    Broad genre tags only ever match exactly."""
    if key_a == key_b:
        return 1.0
    if is_broad_tag(key_a) or is_broad_tag(key_b):
        return 0.0
    families_a = _FAMILIES_BY_KEY.get(key_a)
    families_b = _FAMILIES_BY_KEY.get(key_b)
    if families_a and families_b and families_a & families_b:
        return FAMILY_STRENGTH
    return 0.0


def cooccurrence_strength(shared_works: int, works_with_a: int, works_with_b: int) -> float:
    """Strength of a learned link, from how often two tags share a work (Jaccard), or 0 if too weak."""
    if shared_works < COOCCURRENCE_MIN_SHARED_WORKS:
        return 0.0
    union = works_with_a + works_with_b - shared_works
    if union <= 0:
        return 0.0
    jaccard = shared_works / union
    if jaccard < COOCCURRENCE_MIN_JACCARD:
        return 0.0
    return round(COOCCURRENCE_MAX_STRENGTH * jaccard, 4)
