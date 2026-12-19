from collections.abc import AsyncIterator
from unittest.mock import Mock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from ecommerce import main
from ecommerce.config.settings import settings

LOGIN = "/api/v1/auth/login"
LIMIT = 100


@pytest.fixture
async def small_limit_client(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    # The limit is read when the app is built, so build a throwaway one; building it
    # must not reconfigure the process-wide logging the telemetry tests inspect.
    monkeypatch.setattr(settings.http, "max_body_size", LIMIT)
    monkeypatch.setattr(main, "setup_logging", Mock())
    app: FastAPI = main.create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://test"
    ) as c:
        yield c


async def chunks(size: int) -> AsyncIterator[bytes]:
    for _ in range(size // 10):
        yield b" " * 10


async def test_body_over_the_limit_with_content_length_is_413(
    small_limit_client: AsyncClient,
) -> None:
    response = await small_limit_client.post(LOGIN, content=b" " * (LIMIT + 1))
    assert response.status_code == 413


async def test_chunked_body_over_the_limit_is_413_problem(
    small_limit_client: AsyncClient,
) -> None:
    # No Content-Length: the size is only known by counting what arrives.
    response = await small_limit_client.post(LOGIN, content=chunks(LIMIT * 2))
    assert response.status_code == 413
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == 413


async def test_body_within_the_limit_reaches_the_handler(
    small_limit_client: AsyncClient,
) -> None:
    # An empty JSON object fails validation (422), which proves it got past the limit.
    response = await small_limit_client.post(LOGIN, json={})
    assert response.status_code == 422
