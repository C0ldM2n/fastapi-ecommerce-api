from httpx import AsyncClient
import pytest
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from typer.testing import CliRunner

from ecommerce import cli
from ecommerce.cache import get_catalog_counts
from ecommerce.config.settings import settings
from ecommerce.core.exceptions.base import ConflictError
from ecommerce.modules.auth.models import User
from ecommerce.modules.products.models import Product
from ecommerce.seed import seed_catalog
from ecommerce.uow import AppUnitOfWork

PRODUCTS = "/api/v1/products"


async def seed(session_factory: async_sessionmaker[AsyncSession], redis: Redis) -> int:
    return await seed_catalog(
        AppUnitOfWork(session_factory),
        get_catalog_counts(redis),
        settings.catalog.max_category_depth,
    )


async def count(session: AsyncSession, model: type) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def test_seed_creates_a_browsable_catalog(
    session_factory: async_sessionmaker[AsyncSession], redis: Redis, client: AsyncClient
) -> None:
    assert await seed(session_factory, redis) == 24

    products = (await client.get(PRODUCTS, params={"limit": 100})).json()["items"]
    assert len(products) >= 24

    categories = (await client.get("/api/v1/categories", params={"limit": 100})).json()[
        "items"
    ]
    by_slug = {c["slug"]: c for c in categories}
    assert by_slug["electronics"]["parent_id"] is None
    assert by_slug["phones"]["parent_id"] == by_slug["electronics"]["id"]
    assert by_slug["lighting"]["parent_id"] == by_slug["home"]["id"]

    detail = (await client.get(f"{PRODUCTS}/{products[0]['id']}")).json()
    skus = [v["sku"] for v in detail["variants"]]
    assert len(skus) >= 2
    assert len(set(skus)) == len(skus)
    assert all(v["stock"] > 0 for v in detail["variants"])


async def test_seed_twice_is_a_conflict(
    session_factory: async_sessionmaker[AsyncSession],
    redis: Redis,
    db_session: AsyncSession,
) -> None:
    await seed(session_factory, redis)
    before = await count(db_session, Product)

    with pytest.raises(ConflictError):
        await seed(session_factory, redis)

    assert await count(db_session, Product) == before


async def test_seed_creates_no_users(
    session_factory: async_sessionmaker[AsyncSession],
    redis: Redis,
    db_session: AsyncSession,
) -> None:
    # A fixed demo password in a public repository would be a hole.
    before = await count(db_session, User)
    await seed(session_factory, redis)
    assert await count(db_session, User) == before


async def test_seed_commits_when_redis_is_unreachable(
    session_factory: async_sessionmaker[AsyncSession], db_session: AsyncSession
) -> None:
    # The count cache is only a cache: a failed bump must not abort the seed.
    dead = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=1)
    try:
        assert await seed(session_factory, dead) == 24
    finally:
        await dead.aclose()
    assert await count(db_session, Product) >= 24


# The command runs asyncio.run, a new event loop, so these tests stay sync and fake
# seed_catalog: the test session_factory is bound to the session-scoped loop.
def test_command_prints_the_number_of_products(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake(uow: object, counts: object, max_depth: int) -> int:
        return 24

    monkeypatch.setattr(cli, "seed_catalog", fake)
    result = CliRunner().invoke(cli.app, ["seed"])
    assert result.exit_code == 0
    assert result.stdout == "Seeded 24 products\n"


def test_command_reports_an_already_seeded_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def conflict(uow: object, counts: object, max_depth: int) -> int:
        raise ConflictError("slug already exists")

    monkeypatch.setattr(cli, "seed_catalog", conflict)
    result = CliRunner().invoke(cli.app, ["seed"])
    assert result.exit_code == 1
    assert "already seeded" in result.stderr
    assert "Traceback" not in result.output
