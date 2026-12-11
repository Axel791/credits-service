from httpx import AsyncClient


async def test_task_paths_share_data_and_behaviour_with_v1(client: AsyncClient) -> None:
    payment = {"user_id": 1, "payment_id": "versioned", "amount": 10}
    first = await client.post("/v1/topup", json=payment)
    replay = await client.post("/topup", json=payment)
    assert first.status_code == replay.status_code == 200
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json() == first.json()

    task = await client.post("/generations", json={"user_id": 1})
    assert task.status_code == 201
    done = await client.post(f"/v1/generations/{task.json()['id']}/complete", json={"ok": True})
    assert done.json()["status"] == "done"
    v1 = await client.get("/v1/balance", params={"user_id": 1})
    assert v1.json() == (await client.get("/balance", params={"user_id": 1})).json()


async def test_openapi_documents_v1_and_health_only(client: AsyncClient) -> None:
    paths = set((await client.get("/openapi.json")).json()["paths"])
    assert paths == {
        "/v1/topup",
        "/v1/balance",
        "/v1/generations",
        "/v1/generations/{generation_id}/complete",
        "/health/live",
        "/health/ready",
    }
