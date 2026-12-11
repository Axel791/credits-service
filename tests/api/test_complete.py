from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient

from tests.conftest import CreateGenerationCall, MakeClient, TopUpCall


async def test_complete_failed_refunds_credits(
    client: AsyncClient, top_up: TopUpCall, create_generation: CreateGenerationCall
) -> None:
    await top_up(1, 10)
    created = await create_generation(1)
    assert created.status_code == 201
    task = created.json()
    result = await client.post(f"/generations/{task['id']}/complete", json={"ok": False})
    assert result.status_code == 200
    completed = result.json()
    assert "Idempotent-Replayed" not in result.headers
    assert completed == {**task, "status": "failed", "completed_at": completed["completed_at"]}
    assert datetime.fromisoformat(completed["completed_at"]).utcoffset() == timedelta(0)
    balance = (await client.get("/balance", params={"user_id": 1})).json()
    assert balance["balance"] == 10
    refund, charge, topup = balance["operations"]
    assert topup["kind"] == "topup"
    assert (charge["kind"], charge["amount"], charge["reference"]) == ("charge", -10, task["id"])
    assert (refund["kind"], refund["amount"], refund["reference"]) == ("refund", 10, task["id"])


@pytest.mark.parametrize("ok", [True, False])
async def test_complete_repeat_same_result_is_noop_and_other_result_returns_409(
    client: AsyncClient, top_up: TopUpCall, create_generation: CreateGenerationCall, ok: bool
) -> None:
    await top_up(1, 10)
    created = await create_generation(1)
    assert created.status_code == 201
    task_id = created.json()["id"]
    path = f"/generations/{task_id}/complete"
    first = await client.post(path, json={"ok": ok})
    same = await client.post(path, json={"ok": ok})
    opposite = await client.post(path, json={"ok": not ok})
    assert first.status_code == same.status_code == 200
    assert first.json()["status"] == ("done" if ok else "failed")
    assert first.content == same.content
    assert "Idempotent-Replayed" not in first.headers
    assert same.headers["Idempotent-Replayed"] == "true"
    assert opposite.status_code == 409
    assert opposite.json()["code"] == "GENERATION_ALREADY_COMPLETED"
    balance = (await client.get("/balance", params={"user_id": 1})).json()
    assert balance["balance"] == (0 if ok else 10)
    kinds = [operation["kind"] for operation in balance["operations"]]
    assert kinds == (["charge", "topup"] if ok else ["refund", "charge", "topup"])


async def test_completion_returns_original_cost_after_price_change(
    client: AsyncClient, top_up: TopUpCall, make_client: MakeClient
) -> None:
    await top_up(1, 42)
    async with make_client(generation_cost=17) as original:
        response = await original.post("/generations", json={"user_id": 1})
    assert response.status_code == 201
    task = response.json()
    assert task["cost"] == 17
    async with make_client(generation_cost=40) as updated:
        result = await updated.post(f"/generations/{task['id']}/complete", json={"ok": False})
    assert result.status_code == 200
    assert result.json()["cost"] == 17
    balance = (await client.get("/balance", params={"user_id": 1})).json()
    assert balance["balance"] == 42
    assert [op["amount"] for op in balance["operations"]] == [17, -17, 42]


@pytest.mark.parametrize(
    ("task_id", "status", "code"),
    [
        (str(uuid4()), 404, "GENERATION_NOT_FOUND"),
        ("not-a-uuid", 422, "VALIDATION_ERROR"),
    ],
)
async def test_complete_invalid_or_missing_id(
    client: AsyncClient, task_id: str, status: int, code: str
) -> None:
    response = await client.post(f"/generations/{task_id}/complete", json={"ok": True})
    assert response.status_code == status
    assert response.json()["code"] == code
