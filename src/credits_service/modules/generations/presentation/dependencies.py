from credits_service.bootstrap.dependencies import SessionDep, SettingsDep
from credits_service.modules.billing.contracts import build_billing_facade
from credits_service.modules.generations.application.complete_generation import (
    CompleteGenerationHandler,
)
from credits_service.modules.generations.application.create_generation import (
    CreateGenerationHandler,
)
from credits_service.modules.generations.infrastructure.billing_adapter import BillingAdapter
from credits_service.modules.generations.infrastructure.repositories import (
    SqlAlchemyGenerationRepository,
)
from credits_service.shared_kernel.infrastructure.clock import SystemClock
from credits_service.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


def get_create_generation_handler(
    session: SessionDep, settings: SettingsDep
) -> CreateGenerationHandler:
    return CreateGenerationHandler(
        uow=SqlAlchemyUnitOfWork(session),
        generations=SqlAlchemyGenerationRepository(session),
        credits=BillingAdapter(build_billing_facade(session)),
        clock=SystemClock(),
        cost=settings.generation_cost,
    )


def get_complete_generation_handler(session: SessionDep) -> CompleteGenerationHandler:
    return CompleteGenerationHandler(
        uow=SqlAlchemyUnitOfWork(session),
        generations=SqlAlchemyGenerationRepository(session),
        credits=BillingAdapter(build_billing_facade(session)),
        clock=SystemClock(),
    )
