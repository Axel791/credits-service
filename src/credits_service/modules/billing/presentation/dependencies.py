from credits_service.bootstrap.dependencies import SessionDep
from credits_service.modules.billing.application.queries import GetBalanceHandler
from credits_service.modules.billing.application.top_up import TopUpHandler
from credits_service.modules.billing.infrastructure.balance_reader import SqlAlchemyBalanceReader
from credits_service.modules.billing.infrastructure.repositories import (
    SqlAlchemyAccountRepository,
    SqlAlchemyLedgerRepository,
)
from credits_service.shared_kernel.infrastructure.clock import SystemClock
from credits_service.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


def get_top_up_handler(session: SessionDep) -> TopUpHandler:
    return TopUpHandler(
        uow=SqlAlchemyUnitOfWork(session),
        accounts=SqlAlchemyAccountRepository(session),
        ledger=SqlAlchemyLedgerRepository(session),
        clock=SystemClock(),
    )


def get_balance_handler(session: SessionDep) -> GetBalanceHandler:
    return GetBalanceHandler(
        uow=SqlAlchemyUnitOfWork(session), reader=SqlAlchemyBalanceReader(session)
    )
