import uuid

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.models.tag import Tag
from app.models.user_interaction import UserInteraction
from app.models.user_interaction_tag import UserInteractionTag
from app.models.work import Work
from app.models.work_tag import WorkTag


class RecommendationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_user_interacted_work_ids(self, user_id: uuid.UUID) -> set[uuid.UUID]:
        result = await self.db.execute(
            select(UserInteraction.work_id).where(UserInteraction.user_id == user_id)
        )
        return set(result.scalars().all())

    async def get_user_tag_sentiment_rows(self, user_id: uuid.UUID) -> list[tuple]:
        """(tag_id, tag_name, sentiment, source_work_title) for every tag the user has attached."""
        result = await self.db.execute(
            select(UserInteractionTag.tag_id, Tag.name, UserInteractionTag.sentiment, Work.title)
            .join(Tag, Tag.id == UserInteractionTag.tag_id)
            .join(UserInteraction, UserInteraction.id == UserInteractionTag.interaction_id)
            .join(Work, Work.id == UserInteraction.work_id)
            .where(UserInteraction.user_id == user_id)
        )
        return list(result.all())

    async def get_candidate_works(self, exclude_work_ids: set[uuid.UUID]) -> list[Work]:
        query = select(Work).options(selectinload(Work.work_tags).selectinload(WorkTag.tag))
        if exclude_work_ids:
            query = query.where(Work.id.notin_(exclude_work_ids))
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_tag_cooccurrence(self, tag_ids: set[uuid.UUID]) -> list[tuple]:
        """(tag_id, other_tag_name, shared_works, works_with_tag, works_with_other) for each catalog tag
        that shares at least one work with one of `tag_ids`."""
        if not tag_ids:
            return []
        source = aliased(WorkTag)
        other = aliased(WorkTag)
        counts = select(WorkTag.tag_id, func.count().label("n")).group_by(WorkTag.tag_id).subquery()
        source_counts = aliased(counts)
        other_counts = aliased(counts)
        result = await self.db.execute(
            select(source.tag_id, Tag.name, func.count().label("shared"), source_counts.c.n, other_counts.c.n)
            .join(other, and_(other.work_id == source.work_id, other.tag_id != source.tag_id))
            .join(Tag, Tag.id == other.tag_id)
            .join(source_counts, source_counts.c.tag_id == source.tag_id)
            .join(other_counts, other_counts.c.tag_id == other.tag_id)
            .where(source.tag_id.in_(tag_ids))
            .group_by(source.tag_id, other.tag_id, Tag.name, source_counts.c.n, other_counts.c.n)
        )
        return list(result.all())
