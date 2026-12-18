"""The connection pool, one-transaction-per-request helper and schema set-up."""

from contextlib import contextmanager
from pathlib import Path

from flask import current_app
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def create_pool(config):
    """Open the shared connection pool; each worker process has its own."""
    return ConnectionPool(
        config.database_url,
        min_size=1,
        max_size=config.db_pool_max,
        timeout=config.db_pool_timeout,
        kwargs={
            "row_factory": dict_row,
            # Applied to every pooled connection, so no query can wait or run without limit.
            "options": (f"-c lock_timeout={config.db_lock_timeout_ms}"
                        f" -c statement_timeout={config.db_statement_timeout_ms}"),
        },
        check=ConnectionPool.check_connection,
        open=True,
    )


@contextmanager
def transaction(*, snapshot=False):
    """Borrow a pooled connection for one transaction.

    Use as ``with transaction() as conn``. Leaving the block commits, an exception
    rolls back, and in both cases the connection returns to the pool.

    snapshot=True gives a read-only transaction in which every query sees the same
    committed state, and the database rejects any write.
    """
    with current_app.extensions["db_pool"].connection() as conn:
        if snapshot:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield conn


def drop_all(pool):
    """Delete every table and all its data. Used only by `flask reset-db`."""
    with pool.connection() as conn:
        conn.execute("DROP TABLE IF EXISTS order_items, orders, cart_items, carts, coupons,"
                     " products, users")


def init_db(pool, *, seed=True):
    """Create missing tables and, only in an empty database, load the seed data.

    Existing rows are never touched, so restarting the server cannot undo a role change,
    restore stock or bring back anything that was removed.
    """
    with pool.connection() as conn:
        conn.execute((SQL_DIR / "schema.sql").read_text())
        has_users = conn.execute("SELECT EXISTS (SELECT 1 FROM users) AS found").fetchone()
        if seed and not has_users["found"]:
            conn.execute((SQL_DIR / "seed.sql").read_text())
