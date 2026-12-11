from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.generations.domain.models import Generation
from credits_service.modules.generations.infrastructure.postgres.tables import GenerationRow


class SqlAlchemyGenerationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, generation: Generation) -> None:
        await self._session.execute(insert(GenerationRow).values(**generation.model_dump()))

    async def get_for_update(self, generation_id: UUID) -> Generation | None:
        stmt = (
            select(
                GenerationRow.id,
                GenerationRow.user_id,
                GenerationRow.status,
                GenerationRow.cost,
                GenerationRow.prompt,
                GenerationRow.created_at,
                GenerationRow.completed_at,
            )
            .where(GenerationRow.id == generation_id)
            .with_for_update()
        )
        row = (await self._session.execute(stmt)).mappings().one_or_none()
        return None if row is None else Generation.model_validate(row)

    async def save(self, generation: Generation) -> None:
        await self._session.execute(
            update(GenerationRow)
            .where(GenerationRow.id == generation.id)
            .values(status=generation.status, completed_at=generation.completed_at)
            .execution_options(synchronize_session=False)
        )
