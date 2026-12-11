import pytest
from httpx import AsyncClient

from credits_service.shared_kernel.domain.types import MAX_BIGINT
from tests.conftest import TopUpCall


@pytest.mark.parametrize("amount", [1, 1_000_000])
async def test_topup_accepts_inclusive_limits(client: AsyncClient, amount: int) -> None:
    payload = {"user_id": MAX_BIGINT, "payment_id": "a" * 128, "amount": amount}
    response = await client.post("/topup", json=payload)
    assert response.status_code == 200
    assert response.json() == {
        "operation_id": 1,
        "user_id": MAX_BIGINT,
        "amount": amount,
        "balance_after": amount,
    }
    assert "Idempotent-Replayed" not in response.headers


async def test_topup_replay_same_payment_id_credits_once(client: AsyncClient) -> None:
    payload = {"user_id": 1, "payment_id": "pay.A-1_b:2", "amount": 7}
    first = await client.post("/topup", json=payload)
    replay = await client.post("/topup", json=payload)
    assert first.status_code == replay.status_code == 200
    assert first.content == replay.content
    assert replay.headers["Idempotent-Replayed"] == "true"
    balance = (await client.get("/balance", params={"user_id": 1})).json()
    assert balance["balance"] == 7
    assert len(balance["operations"]) == 1


async def test_replay_returns_original_operation_after_later_topup(
    client: AsyncClient, top_up: TopUpCall
) -> None:
    payload = {"user_id": 1, "payment_id": "first", "amount": 10}
    first = await client.post("/topup", json=payload)
    await top_up(user_id=1, amount=20, payment_id="second")
    replay = await client.post("/topup", json=payload)
    assert first.status_code == replay.status_code == 200
    assert first.content == replay.content
    assert replay.json()["balance_after"] == 10
    balance = (await client.get("/balance", params={"user_id": 1})).json()
    assert balance["balance"] == 30
    assert len(balance["operations"]) == 2


@pytest.mark.parametrize(("user_id", "amount"), [(1, 11), (2, 10)])
async def test_conflicting_payment_id_returns_409(
    client: AsyncClient, top_up: TopUpCall, user_id: int, amount: int
) -> None:
    await top_up(user_id=1, amount=10, payment_id="shared")
    response = await client.post(
        "/topup", json={"user_id": user_id, "payment_id": "shared", "amount": amount}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "PAYMENT_ID_CONFLICT"
    first = (await client.get("/balance", params={"user_id": 1})).json()
    second = (await client.get("/balance", params={"user_id": 2})).json()
    assert first["balance"] == 10
    assert len(first["operations"]) == 1
    assert second["balance"] == 0
    assert second["operations"] == []
