from uuid import uuid7

from httpx import AsyncClient
import pytest

from ecommerce.config.settings import settings
from tests.modules.catalog import Json

PRODUCTS = "/api/v1/products"


async def test_brand_and_category_reads_are_publicly_cacheable(
    client: AsyncClient, brand: Json, category: Json
) -> None:
    paths = [
        "/api/v1/brands",
        f"/api/v1/brands/{brand['id']}",
        "/api/v1/categories",
        f"/api/v1/categories/{category['id']}",
    ]
    for path in paths:
        response = await client.get(path)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "public, max-age=60", path


async def test_product_reads_are_not_cached(client: AsyncClient, product: Json) -> None:
    # Stock changes with every order, so a cached page would show stock that is gone.
    for path in (PRODUCTS, f"{PRODUCTS}/{product['id']}"):
        response = await client.get(path)
        assert response.status_code == 200, path
        assert "cache-control" not in response.headers, path


async def test_a_missing_brand_is_not_cacheable(client: AsyncClient) -> None:
    response = await client.get(f"/api/v1/brands/{uuid7()}")
    assert response.status_code == 404
    assert "cache-control" not in response.headers


async def test_max_age_follows_the_setting(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings.catalog, "cache_max_age", 5)
    response = await client.get("/api/v1/brands")
    assert response.headers["cache-control"] == "public, max-age=5"
