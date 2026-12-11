from httpx import AsyncClient

from tests.conftest import TopUpCall


async def test_payment_conflict_uses_problem_details(
    client: AsyncClient, top_up: TopUpCall
) -> None:
    await top_up(user_id=1, amount=10, payment_id="existing")
    response = await client.post(
        "/topup", json={"user_id": 1, "amount": 9, "payment_id": "existing"}
    )
    assert response.status_code == 409
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json() == {
        "type": "/problems/payment-id-conflict",
        "title": "Payment id conflict",
        "status": 409,
        "detail": "payment_id 'existing' was already used with different data",
        "code": "PAYMENT_ID_CONFLICT",
    }


async def test_unknown_path_uses_problem_details(client: AsyncClient) -> None:
    response = await client.get("/unknown")
    assert response.status_code == 404
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json() == {
        "type": "/problems/http-404",
        "title": "Http 404",
        "status": 404,
        "detail": "Not Found",
        "code": "HTTP_404",
    }


async def test_openapi_advertises_problem_details(client: AsyncClient) -> None:
    document = (await client.get("/openapi.json")).json()
    assert "ProblemOut" in document["components"]["schemas"]
    for path, method, statuses in [
        ("/topup", "post", (409, 422, 503)),
        ("/balance", "get", (422, 503)),
    ]:
        responses = document["paths"][path][method]["responses"]
        for status in statuses:
            assert responses[str(status)]["content"] == {
                "application/problem+json": {"schema": {"$ref": "#/components/schemas/ProblemOut"}}
            }
