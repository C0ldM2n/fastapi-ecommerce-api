from typing import Any

from ecommerce.config.settings import DatabaseSettings, settings
from ecommerce.core.db.sessions import engine


def test_pool_follows_the_settings() -> None:
    pool: Any = engine.pool
    db = settings.database
    assert (pool.size(), pool._max_overflow, pool.timeout()) == (
        db.pool_size,
        db.max_overflow,
        db.pool_timeout,
    )


def test_pool_defaults_are_the_sqlalchemy_ones() -> None:
    db = DatabaseSettings(url="postgresql+asyncpg://a:b@localhost/x")
    assert (db.pool_size, db.max_overflow, db.pool_timeout) == (5, 10, 30)


def test_sql_parameters_stay_out_of_errors_unless_debug() -> None:
    # Error messages (and so logs) would otherwise carry submitted values.
    assert engine.sync_engine.hide_parameters is not settings.logger.debug
