from typing import Protocol

from credits_service.modules.billing.domain.models import Account, LedgerEntry, OperationKind


class AccountRepository(Protocol):
    """Storage of the Account aggregate together with its ledger.

    The domain does not know where accounts live. PostgreSQL implements this port today, and an
    adapter over REST or gRPC can implement it later. Any implementation must give out an account
    for change to one caller at a time until the unit of work ends (PostgreSQL uses
    SELECT ... FOR UPDATE) and must store an operation reference only once per kind.
    """

    async def get_for_update(self, user_id: int) -> Account | None: ...
    async def get_or_create_for_update(self, user_id: int) -> Account: ...
    async def find_entry(self, kind: OperationKind, reference: str) -> LedgerEntry | None: ...
    async def save(self, account: Account) -> list[LedgerEntry]: ...
