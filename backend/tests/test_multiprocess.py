"""The same guarantees hold when requests arrive in separate OS processes.

The threaded tests share one interpreter and one pool. Here every shopper is its own process
with its own application and connection pool, as with gunicorn workers, so the only thing
they share is the database.
"""

import multiprocessing

from app import create_app
from app.auth import issue_token
from app.config import Config

from .conftest import TEST_DATABASE_URL, TEST_SECRET

PROCESSES = 8
LAST_ONE = "Limited Edition Desk Mat"  # seeded with 3 in stock


def _shopper(user_id, cart_id, subtotal, coupon, barrier, results):
    """Runs in a child process: build an app, wait for the others, then check out."""
    app = create_app(Config(database_url=TEST_DATABASE_URL, auth_enabled=True,
                            jwt_secret=TEST_SECRET, db_pool_max=2))
    token = issue_token(TEST_SECRET, user_id, "customer", 600)
    body = {"expected_subtotal_cents": subtotal}
    if coupon:
        body["coupon_code"] = coupon
    client = app.test_client()
    barrier.wait(timeout=60)
    response = client.post(f"/api/v1/carts/{cart_id}/checkout", json=body,
                           headers={"Authorization": f"Bearer {token}"})
    results.put((response.status_code, response.get_json()))
    app.extensions["db_pool"].close()


def _checkout_in_separate_processes(carts, coupon=None):
    context = multiprocessing.get_context("spawn")
    barrier, results = context.Barrier(len(carts)), context.Queue()
    processes = [
        context.Process(target=_shopper, args=(
            cart["user_id"], cart["id"], cart["subtotal_cents"], coupon, barrier, results))
        for cart in carts]
    for process in processes:
        process.start()
    outcomes = [results.get(timeout=120) for _ in processes]
    for process in processes:
        process.join(timeout=60)
        assert process.exitcode == 0
    return outcomes


def test_stock_is_not_oversold_across_processes(store):
    product = store.product(LAST_ONE)
    carts = [store.cart({product["id"]: 1}, user_id=1 + n % 4) for n in range(PROCESSES)]

    outcomes = _checkout_in_separate_processes(carts)

    statuses = sorted(status for status, _ in outcomes)
    assert statuses == [201] * product["inventory"] + [409] * (PROCESSES - product["inventory"])
    assert {body["error"]["code"] for status, body in outcomes if status == 409} \
        == {"insufficient_stock"}
    assert store.inventory(product["id"]) == 0
    assert store.sql("SELECT count(*) AS n FROM orders")[0]["n"] == product["inventory"]


def test_a_coupon_is_redeemed_once_across_processes(store):
    # A different product in each cart, so that product locks cannot serialise the checkouts:
    # only the coupon's own lock stands between them.
    product_ids = [row["id"] for row in store.sql("SELECT id FROM products ORDER BY id LIMIT 4")]
    carts = [store.cart({product_id: 1}, user_id=1 + n)
             for n, product_id in enumerate(product_ids)]

    outcomes = _checkout_in_separate_processes(carts, coupon="WELCOME10")

    assert sorted(status for status, _ in outcomes) == [201, 409, 409, 409]
    assert {body["error"]["code"] for status, body in outcomes if status == 409} \
        == {"coupon_already_redeemed"}
    assert store.sql("SELECT count(*) AS n FROM orders WHERE coupon_code = 'WELCOME10'"
                     )[0]["n"] == 1
