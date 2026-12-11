from credits_service.modules.billing.application.commands import TopUp, TopUpResult
from credits_service.modules.billing.domain.errors import DuplicateLedgerEntry, PaymentIdConflict
from credits_service.modules.billing.domain.models import OperationKind
from credits_service.modules.billing.domain.repositories import AccountRepository, LedgerRepository
from credits_service.shared_kernel.application.clock import Clock
from credits_service.shared_kernel.application.uow import UnitOfWork


class TopUpHandler:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        accounts: AccountRepository,
        ledger: LedgerRepository,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._accounts = accounts
        self._ledger = ledger
        self._clock = clock

    async def __call__(self, command: TopUp) -> TopUpResult:
        try:
            return await self._execute(command)
        except DuplicateLedgerEntry:
            # Different accounts may race on a shared payment ID. Read the winner after rollback.
            try:
                return await self._execute(command)
            except DuplicateLedgerEntry as exc:
                raise PaymentIdConflict(payment_id=command.payment_id) from exc

    async def _execute(self, command: TopUp) -> TopUpResult:
        async with self._uow:
            account = await self._accounts.get_or_create_for_update(command.user_id)
            existing = await self._ledger.find(OperationKind.TOPUP, command.payment_id)
            if existing is not None:
                if existing.user_id == command.user_id and existing.amount == command.amount:
                    return TopUpResult(entry=existing, replayed=True)
                raise PaymentIdConflict(payment_id=command.payment_id)

            account.top_up(
                payment_id=command.payment_id,
                amount=command.amount,
                now=self._clock.now(),
            )
            (entry,) = await self._accounts.save(account)
            await self._uow.commit()
            return TopUpResult(entry=entry, replayed=False)
