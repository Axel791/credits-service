from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.billing.application.facade import BillingFacade, BillingFacadeImpl
from credits_service.modules.billing.infrastructure.repositories import (
    SqlAlchemyAccountRepository,
    SqlAlchemyLedgerRepository,
)
from credits_service.shared_kernel.application.clock import Clock
from credits_service.shared_kernel.infrastructure.clock import SystemClock


def build_billing_facade(session: AsyncSession, *, clock: Clock | None = None) -> BillingFacade:
    return BillingFacadeImpl(
        accounts=SqlAlchemyAccountRepository(session),
        ledger=SqlAlchemyLedgerRepository(session),
        clock=clock or SystemClock(),
    )
