"""Billing use cases assembled from one database session.

Every entrypoint (HTTP today, gRPC or a message consumer later) builds handlers here, so a new
transport only maps its input to a command and never repeats the wiring.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.billing.application.facade import BillingFacade, BillingFacadeImpl
from credits_service.modules.billing.application.queries import GetBalanceHandler
from credits_service.modules.billing.application.top_up import TopUpHandler
from credits_service.modules.billing.infrastructure.postgres.balance_reader import (
    SqlAlchemyBalanceReader,
)
from credits_service.modules.billing.infrastructure.postgres.repositories import (
    SqlAlchemyAccountRepository,
)
from credits_service.shared_kernel.application.clock import Clock
from credits_service.shared_kernel.infrastructure.clock import SystemClock
from credits_service.shared_kernel.infrastructure.postgres.uow import SqlAlchemyUnitOfWork


def build_billing_facade(session: AsyncSession, *, clock: Clock | None = None) -> BillingFacade:
    return BillingFacadeImpl(
        accounts=SqlAlchemyAccountRepository(session), clock=clock or SystemClock()
    )


def build_top_up_handler(session: AsyncSession, *, clock: Clock | None = None) -> TopUpHandler:
    return TopUpHandler(
        uow=SqlAlchemyUnitOfWork(session),
        accounts=SqlAlchemyAccountRepository(session),
        clock=clock or SystemClock(),
    )


def build_balance_handler(session: AsyncSession) -> GetBalanceHandler:
    return GetBalanceHandler(
        uow=SqlAlchemyUnitOfWork(session), reader=SqlAlchemyBalanceReader(session)
    )
