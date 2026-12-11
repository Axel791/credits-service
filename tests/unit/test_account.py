from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from credits_service.modules.billing.domain.errors import (
    BalanceLimitExceeded,
    InsufficientCredits,
    InvalidAmount,
    InvalidRefund,
)
from credits_service.modules.billing.domain.models import (
    Account,
    LedgerEntry,
    LedgerEntryDraft,
    OperationKind,
    validate_refund_capacity,
)
from credits_service.shared_kernel.domain.types import MAX_BIGINT

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_top_up_records_the_new_balance_and_payment() -> None:
    account = Account(user_id=3, balance=12)
    draft = account.top_up(payment_id="order:1", amount=8, now=NOW)
    assert account.balance == 20
    assert draft == LedgerEntryDraft(
        user_id=3,
        kind=OperationKind.TOPUP,
        amount=8,
        balance_after=20,
        reference="order:1",
        created_at=NOW,
    )
    assert account.pull_pending_entries() == [draft]


@pytest.mark.parametrize(("amount", "remaining"), [(3, 7), (10, 0)])
def test_charge_deducts_cost(amount: int, remaining: int) -> None:
    account = Account(user_id=3, balance=10)
    draft = account.charge(amount=amount, reference="generation", now=NOW)
    assert account.balance == remaining
    assert draft == LedgerEntryDraft(
        user_id=3,
        kind=OperationKind.CHARGE,
        amount=-amount,
        balance_after=remaining,
        reference="generation",
        created_at=NOW,
    )
    assert account.pull_pending_entries() == [draft]


def test_charge_with_insufficient_credits_leaves_account_untouched() -> None:
    account = Account(user_id=1, balance=4)
    with pytest.raises(InsufficientCredits, match="Balance 4, required 5") as error:
        account.charge(amount=5, reference="generation", now=NOW)
    assert (error.value.balance, error.value.required) == (4, 5)
    assert account.balance == 4
    assert account.pull_pending_entries() == []


@pytest.mark.parametrize("amount", [0, -1])
def test_top_up_and_charge_require_positive_amount(amount: int) -> None:
    account = Account(user_id=1, balance=10)
    with pytest.raises(InvalidAmount, match="Amount must be positive") as topup_error:
        account.top_up(payment_id="order", amount=amount, now=NOW)
    with pytest.raises(InvalidAmount, match="Amount must be positive") as charge_error:
        account.charge(amount=amount, reference="generation", now=NOW)
    assert topup_error.value.amount == charge_error.value.amount == amount
    assert account.balance == 10
    assert account.pull_pending_entries() == []


def saved_entry(*, user_id: int, kind: OperationKind, amount: int) -> LedgerEntry:
    return LedgerEntry(
        id=8,
        user_id=user_id,
        kind=kind,
        amount=amount,
        balance_after=0,
        reference="generation",
        created_at=NOW,
    )


def test_refund_reimburses_the_original_charge_amount() -> None:
    account = Account(user_id=1, balance=2)
    charge = saved_entry(user_id=1, kind=OperationKind.CHARGE, amount=-17)
    draft = account.refund(charge=charge, now=NOW)
    assert account.balance == 19
    assert draft == LedgerEntryDraft(
        user_id=1,
        kind=OperationKind.REFUND,
        amount=17,
        balance_after=19,
        reference=charge.reference,
        created_at=NOW,
    )
    assert account.pull_pending_entries() == [draft]


@pytest.mark.parametrize(
    ("kind", "owner", "amount"),
    [(OperationKind.TOPUP, 1, 10), (OperationKind.CHARGE, 2, -10)],
)
def test_invalid_refund_leaves_account_untouched(
    kind: OperationKind, owner: int, amount: int
) -> None:
    account = Account(user_id=1, balance=3)
    entry = saved_entry(user_id=owner, kind=kind, amount=amount)
    with pytest.raises(InvalidRefund, match="Ledger entry 8 cannot be refunded") as error:
        account.refund(charge=entry, now=NOW)
    assert error.value.entry_id == entry.id
    assert account.balance == 3
    assert account.pull_pending_entries() == []


def test_negative_balance_assignment_fails() -> None:
    account = Account(user_id=1, balance=10)
    with pytest.raises(ValidationError):
        account.balance = -5
    assert account.balance == 10


def test_pull_pending_entries_drains_entries_in_operation_order() -> None:
    account = Account(user_id=1, balance=0)
    first = account.top_up(payment_id="pay", amount=10, now=NOW)
    second = account.charge(amount=3, reference="task", now=NOW)
    assert account.pull_pending_entries() == [first, second]
    assert account.pull_pending_entries() == []


@pytest.mark.parametrize(
    ("kind", "amount"),
    [
        (OperationKind.CHARGE, 1),
        (OperationKind.CHARGE, 0),
        (OperationKind.TOPUP, -1),
        (OperationKind.TOPUP, 0),
        (OperationKind.REFUND, -1),
        (OperationKind.REFUND, 0),
    ],
)
def test_invalid_ledger_entry_sign_is_rejected(kind: OperationKind, amount: int) -> None:
    data = {
        "user_id": 1,
        "kind": kind,
        "amount": amount,
        "balance_after": 10,
        "reference": "entry",
        "created_at": NOW,
    }
    with pytest.raises(ValidationError):
        LedgerEntryDraft.model_validate(data)
    with pytest.raises(ValidationError):
        LedgerEntry.model_validate({"id": 1, **data})


@pytest.mark.parametrize("reference", ["", "x" * 129])
def test_invalid_reference_preserves_balance_and_earlier_draft(reference: str) -> None:
    account = Account(user_id=1, balance=0)
    previous = account.top_up(payment_id="valid", amount=10, now=NOW)
    with pytest.raises(ValidationError):
        account.charge(amount=1, reference=reference, now=NOW)
    assert account.balance == 10
    with pytest.raises(ValidationError):
        account.top_up(payment_id=reference, amount=2, now=NOW)
    assert account.balance == 10
    assert account.pull_pending_entries() == [previous]


def test_bigint_overflow_preserves_balance_and_earlier_draft() -> None:
    account = Account(user_id=1, balance=MAX_BIGINT - 1)
    previous = account.top_up(payment_id="last-credit", amount=1, now=NOW)
    with pytest.raises(BalanceLimitExceeded, match="balance") as caught:
        account.top_up(payment_id="too-large", amount=1, now=NOW)
    assert caught.value.code == "BALANCE_LIMIT_EXCEEDED"
    assert (caught.value.balance, caught.value.amount) == (MAX_BIGINT, 1)
    assert account.balance == MAX_BIGINT
    with pytest.raises(BalanceLimitExceeded, match="balance"):
        account.refund(charge=saved_entry(user_id=1, kind=OperationKind.CHARGE, amount=-1), now=NOW)
    assert account.balance == MAX_BIGINT
    assert account.pull_pending_entries() == [previous]


@pytest.mark.parametrize(("field", "replacement"), [("balance", 99), ("user_id", 7)])
def test_account_fields_can_only_change_through_operations(field: str, replacement: int) -> None:
    account = Account.model_validate({"user_id": 1, "balance": 2})
    accounts = {account: "original"}
    with pytest.raises(ValidationError):
        setattr(account, field, replacement)
    assert accounts[account] == "original"
    assert account.model_dump() == {"user_id": 1, "balance": 2}
    assert not account.pull_pending_entries()


def test_stored_ledger_entry_is_immutable_and_uses_identity() -> None:
    charge = saved_entry(user_id=1, kind=OperationKind.CHARGE, amount=-1)
    attributes = charge.model_dump()
    loaded = LedgerEntry.model_validate({**attributes, "amount": -2})
    assert loaded == charge
    assert hash(loaded) == hash(charge)
    lookup = {charge: "original"}
    for field, replacement in (("id", 23), ("amount", -2), ("kind", OperationKind.REFUND)):
        with pytest.raises(ValidationError):
            setattr(charge, field, replacement)
    assert lookup[charge] == "original"
    assert charge.model_dump() == attributes


def test_capacity_check_preserves_room_for_all_pending_refunds() -> None:
    pending_refunds = 20
    validate_refund_capacity(balance=MAX_BIGINT - 26, amount=6, reserved_refunds=pending_refunds)
    with pytest.raises(BalanceLimitExceeded) as caught:
        validate_refund_capacity(
            balance=MAX_BIGINT - 26, amount=7, reserved_refunds=pending_refunds
        )
    assert caught.value.reserved_refunds == pending_refunds
    assert caught.value.balance == MAX_BIGINT - 26
    assert caught.value.amount == 7


def test_capacity_check_rejects_negative_refund_reserve() -> None:
    with pytest.raises(ValueError, match="negative"):
        validate_refund_capacity(balance=3, amount=5, reserved_refunds=-1)
