import asyncio
from collections import Counter

from httpx import AsyncClient

from tests.conftest import CreateGenerationCall, TopUpCall


async def test_parallel_failed_completions_refund_once(
    client: AsyncClient, top_up: TopUpCall, create_generation: CreateGenerationCall
) -> None:
    await top_up(1, 27, "deposit")
    created = await create_generation(1)
    assert created.status_code == 201
    task_id = created.json()["id"]
    path = f"/generations/{task_id}/complete"
    responses = await asyncio.gather(*(client.post(path, json={"ok": False}) for _ in range(10)))
    assert all(r.status_code == 200 for r in responses)
    assert len({r.content for r in responses}) == 1
    assert responses[0].json()["status"] == "failed"
    assert Counter(r.headers.get("Idempotent-Replayed") for r in responses) == {None: 1, "true": 9}
    response = await client.get("/balance", params={"user_id": 1})
    assert response.status_code == 200
    balance = response.json()
    assert balance["balance"] == 27
    assert [(op["kind"], op["amount"], op["reference"]) for op in balance["operations"]] == [
        ("refund", 10, task_id),
        ("charge", -10, task_id),
        ("topup", 27, "deposit"),
    ]


async def test_parallel_mixed_completions_have_single_winner(
    client: AsyncClient, top_up: TopUpCall, create_generation: CreateGenerationCall
) -> None:
    await top_up(1, 27, "deposit")
    created = await create_generation(1)
    assert created.status_code == 201
    task_id = created.json()["id"]
    path = f"/generations/{task_id}/complete"
    requests = [True, False] * 5
    responses = await asyncio.gather(*(client.post(path, json={"ok": ok}) for ok in requests))
    winners = [r for r in responses if r.status_code == 200]
    assert len(winners) == 5
    assert len({r.content for r in winners}) == 1
    assert Counter(r.headers.get("Idempotent-Replayed") for r in winners) == {None: 1, "true": 4}
    target = winners[0].json()["status"]
    assert target in {"done", "failed"}
    for ok, response in zip(requests, responses, strict=True):
        if ok == (target == "done"):
            assert response.status_code == 200
        else:
            assert response.status_code == 409
            assert response.json()["code"] == "GENERATION_ALREADY_COMPLETED"
            assert "Idempotent-Replayed" not in response.headers

    current = await client.get("/balance", params={"user_id": 1})
    assert current.status_code == 200
    balance = current.json()
    expected_ops = [("charge", -10, task_id), ("topup", 27, "deposit")]
    if target == "failed":
        expected_ops.insert(0, ("refund", 10, task_id))
    assert balance["balance"] == (27 if target == "failed" else 17)
    assert [
        (op["kind"], op["amount"], op["reference"]) for op in balance["operations"]
    ] == expected_ops
