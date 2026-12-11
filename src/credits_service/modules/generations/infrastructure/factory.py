"""Generation use cases assembled from one database session, shared by every entrypoint."""

from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.billing.contracts import build_billing_facade
from credits_service.modules.generations.application.complete_generation import (
    CompleteGenerationHandler,
)
from credits_service.modules.generations.application.create_generation import (
    CreateGenerationHandler,
)
from credits_service.modules.generations.infrastructure.billing_adapter import BillingAdapter
from credits_service.modules.generations.infrastructure.postgres.repositories import (
    SqlAlchemyGenerationRepository,
)
from credits_service.shared_kernel.application.clock import Clock
from credits_service.shared_kernel.infrastructure.clock import SystemClock
from credits_service.shared_kernel.infrastructure.postgres.uow import SqlAlchemyUnitOfWork


def build_create_generation_handler(
    session: AsyncSession, *, cost: int, clock: Clock | None = None
) -> CreateGenerationHandler:
    resolved = clock or SystemClock()
    return CreateGenerationHandler(
        uow=SqlAlchemyUnitOfWork(session),
        generations=SqlAlchemyGenerationRepository(session),
        credits=BillingAdapter(build_billing_facade(session, clock=resolved)),
        clock=resolved,
        cost=cost,
    )


def build_complete_generation_handler(
    session: AsyncSession, *, clock: Clock | None = None
) -> CompleteGenerationHandler:
    resolved = clock or SystemClock()
    return CompleteGenerationHandler(
        uow=SqlAlchemyUnitOfWork(session),
        generations=SqlAlchemyGenerationRepository(session),
        credits=BillingAdapter(build_billing_facade(session, clock=resolved)),
        clock=resolved,
    )
