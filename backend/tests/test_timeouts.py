"""No query may wait or run without limit, and a timeout is a retryable 503."""

import psycopg
import pytest

from app import checkout, create_app
from app.auth import issue_token
from app.config import Config

from .conftest import TEST_DATABASE_URL, TEST_SECRET, V1


def app_with(**settings):
    return create_app(Config(database_url=TEST_DATABASE_URL, auth_enabled=True,
                             jwt_secret=TEST_SECRET, db_pool_max=2, **settings))


def post_checkout(app, cart):
    token = issue_token(TEST_SECRET, cart["user_id"], "customer", 600)
    return app.test_client().post(
        f"{V1}/carts/{cart['id']}/checkout",
        json={"expected_subtotal_cents": cart["subtotal_cents"]},
        headers={"Authorization": f"Bearer {token}"})


def test_every_pooled_connection_carries_the_timeouts():
    app = app_with(db_lock_timeout_ms=1234, db_statement_timeout_ms=5678)
    try:
        with app.extensions["db_pool"].connection() as conn:
            assert conn.execute("SHOW lock_timeout").fetchone()["lock_timeout"] == "1234ms"
            statement = conn.execute("SHOW statement_timeout").fetchone()["statement_timeout"]
            assert statement == "5678ms"
    finally:
        app.extensions["db_pool"].close()


def test_a_checkout_stuck_behind_a_lock_gives_up_with_503_and_can_be_retried(store):
    mouse = store.product("Wireless Mouse")["id"]
    cart = store.cart({mouse: 1})
    app = app_with(db_lock_timeout_ms=300)
    try:
        with psycopg.connect(TEST_DATABASE_URL) as blocker:
            blocker.execute("SELECT 1 FROM products WHERE id = %s FOR UPDATE", (mouse,))
            response = post_checkout(app, cart)  # the product row is locked by someone else
            assert response.status_code == 503
            assert response.get_json()["error"]["code"] == "service_busy"
        # The lock is gone and the failed attempt left no trace, so the same request now works.
        assert post_checkout(app, cart).status_code == 201
        assert store.inventory(mouse) == 99
    finally:
        app.extensions["db_pool"].close()


def test_a_query_over_the_statement_limit_is_cancelled():
    app = app_with(db_statement_timeout_ms=200)
    try:
        with (pytest.raises(psycopg.errors.QueryCanceled),
              app.extensions["db_pool"].connection() as conn):
            conn.execute("SELECT pg_sleep(2)")
    finally:
        app.extensions["db_pool"].close()


def test_a_cancelled_query_is_reported_as_a_retryable_503(store, monkeypatch):
    def too_slow(*args, **kwargs):
        raise psycopg.errors.QueryCanceled("canceling statement due to statement timeout")

    monkeypatch.setattr(checkout, "checkout", too_slow)
    status, body = store.checkout(store.cart({store.product("Wireless Mouse")["id"]: 1}))
    assert (status, body["error"]["code"]) == (503, "service_busy")
