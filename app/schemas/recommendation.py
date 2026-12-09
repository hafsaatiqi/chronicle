from pydantic import BaseModel

from app.schemas.work import WorkResponse


class MatchedTag(BaseModel):
    tag_name: str
    sentiment: str
    weight: float
    source_works: list[str]
    # EXACT: the work carries your tag (or a spelling of it). RELATED: it carries a related tag.
    match_type: str = "EXACT"
    # Your tag behind this match, when it's worded differently from tag_name (e.g. "moral ambiguity"
    # for a work tagged "antihero").
    via_tag: str | None = None


class RecommendationResponse(BaseModel):
    work: WorkResponse
    score: float
    matched_tags: list[MatchedTag]
