"""
Database connection management.

A single asyncpg pool for the process, created on startup and closed on
shutdown. asyncpg rather than SQLAlchemy ORM: the queries here are
spatial and JSONB-heavy, both of which are far clearer written as SQL
than coaxed out of an ORM, and the repository interface already provides
the abstraction boundary an ORM would otherwise justify.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"

_pool = None


async def init_pool(dsn: str, min_size: int = 2, max_size: int = 10):
    """Create the connection pool and apply migrations."""
    global _pool
    import asyncpg

    _pool = await asyncpg.create_pool(
        dsn=dsn, min_size=min_size, max_size=max_size, command_timeout=60
    )
    logger.info("Database pool created")
    await apply_migrations()
    return _pool


async def apply_migrations():
    """
    Apply every .sql file in migrations/, in filename order.

    Deliberately simple: the schema is written to be idempotent
    (CREATE ... IF NOT EXISTS throughout), so re-running is safe and no
    migration-version table is needed at this stage.
    """
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        logger.warning("No migrations found in %s", MIGRATIONS_DIR)
        return

    async with _pool.acquire() as connection:
        for path in files:
            logger.info("Applying migration %s", path.name)
            await connection.execute(path.read_text())
    logger.info("Migrations applied: %s", ", ".join(f.name for f in files))


async def close_pool():
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        logger.info("Database pool closed")


def get_pool():
    if _pool is None:
        raise RuntimeError(
            "Database pool is not initialised. Either STORAGE_BACKEND is "
            "'memory', or the application lifespan did not run."
        )
    return _pool
