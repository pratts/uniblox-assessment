"""Connections must go back to the pool however a request ends."""

import uuid
from contextlib import ExitStack

import psycopg
import pytest

from app import checkout, reports, routes
from app.db import transaction

from .conftest import CONCURRENCY, V1, run_together


@pytest.fixture
def assert_all_returned(app):
    def check():
        stats = app.extensions["db_pool"].get_stats()
        assert stats["pool_available"] == stats["pool_size"], stats
        assert stats["requests_waiting"] == 0, stats
    return check


def test_connections_return_whatever_the_outcome(store, monkeypatch, assert_all_returned):
    mouse = store.product("Wireless Mouse")["id"]
    cart = store.cart({mouse: 1})

    assert store.checkout(cart)[0] == 201                                  # success
    assert store.checkout(cart)[0] == 200                                  # replay
    assert store.call("GET", f"/carts/{uuid.uuid4()}")[0] == 404           # not found
    assert store.checkout(store.cart({}))[0] == 409                        # conflict
    assert store.call("PUT", f"/carts/{cart['id']}/items/{mouse}", json={})[0] == 400
    assert store.call("GET", "/products", headers={})[0] == 401            # before any query
    assert store.call("GET", "/admin/report", user=1)[0] == 403
    assert store.call("GET", "/admin/report")[0] == 200                    # snapshot transaction
    assert_all_returned()

    def explode(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(checkout, "_place_order", explode)
    assert store.checkout(store.cart({mouse: 1}))[0] == 500                # mid-transaction crash
    monkeypatch.undo()
    monkeypatch.setattr(reports, "summary", explode)
    assert store.call("GET", "/admin/report")[0] == 500                    # crash in a snapshot
    assert_all_returned()


def test_more_simultaneous_requests_than_connections_all_finish_and_return(
        store, assert_all_returned):
    pool_size = store.app.config["STORE"].db_pool_max
    requests = pool_size * 4
    assert requests > CONCURRENCY

    results = run_together(*[lambda: store.call("GET", "/products")] * requests)

    assert [status for status, _ in results] == [200] * requests
    assert_all_returned()


def test_a_snapshot_transaction_rejects_writes(app, assert_all_returned):
    with (app.app_context(), pytest.raises(psycopg.errors.ReadOnlySqlTransaction),
          transaction(snapshot=True) as conn):
        conn.execute("UPDATE products SET inventory = 0")
    assert_all_returned()


def test_every_read_route_runs_in_a_snapshot_and_every_write_does_not(store, monkeypatch):
    cart = store.cart({1: 1})
    _, order = store.checkout(cart)
    seen = []
    real = routes.transaction
    monkeypatch.setattr(routes, "transaction", lambda **kw: (seen.append(kw), real(**kw))[1])

    reads = ["/products", "/coupons", f"/carts/{cart['id']}", f"/orders/{order['id']}",
             "/admin/orders", "/admin/report"]
    for path in reads:
        assert store.call("GET", path)[0] == 200
    assert seen == [{"snapshot": True}] * len(reads)

    seen.clear()
    store.call("POST", "/carts")
    store.call("PUT", f"/carts/{store.cart({})['id']}/items/1", json={"quantity": 1})
    store.call("POST", "/admin/coupons")
    assert seen
    assert all(call == {"snapshot": False} for call in seen)


def test_a_busy_pool_answers_503_and_recovers(app, store, assert_all_returned):
    pool = app.extensions["db_pool"]
    original_timeout = pool.timeout
    headers = {"Authorization": f"Bearer {store.token(1)}"}  # needs the pool, so get it first
    try:
        with ExitStack() as held:
            for _ in range(pool.max_size):
                held.enter_context(pool.connection())  # every connection is in use
            pool.timeout = 0.2  # do not wait the full production timeout in a test
            response = app.test_client().get(f"{V1}/products", headers=headers)
        assert response.status_code == 503
        assert response.get_json()["error"]["code"] == "service_busy"
    finally:
        pool.timeout = original_timeout
    assert store.call("GET", "/products")[0] == 200  # recovers once connections come back
    assert_all_returned()
