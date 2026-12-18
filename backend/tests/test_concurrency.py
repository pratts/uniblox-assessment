"""Competing and repeated operations. These are the tests that matter most."""

import pytest

from .conftest import CONCURRENCY, error_codes, run_together


def test_limited_stock_is_never_oversold(store):
    mat = store.product("Limited Edition Desk Mat")
    carts = [store.cart({mat["id"]: 1}) for _ in range(CONCURRENCY)]

    results = run_together(*[lambda c=c: store.checkout(c) for c in carts])

    assert [status for status, _ in results].count(201) == 3
    assert error_codes(results) == ["insufficient_stock"] * (CONCURRENCY - 3)
    assert store.inventory(mat["id"]) == 0


def test_simultaneous_retries_create_one_order(store):
    mouse = store.product("Wireless Mouse")
    cart = store.cart({mouse["id"]: 2})

    results = run_together(*[lambda: store.checkout(cart)] * CONCURRENCY)

    assert sorted(status for status, _ in results) == [200] * (CONCURRENCY - 1) + [201]
    assert len({body["id"] for _, body in results}) == 1
    assert store.inventory(mouse["id"]) == mouse["inventory"] - 2


def test_coupon_is_redeemed_by_exactly_one_checkout(store):
    # Different products, so only the coupon can serialise these checkouts.
    products = store.sql("SELECT id, inventory FROM products ORDER BY id")
    carts = [store.cart({p["id"]: 1}) for p in products]

    results = run_together(*[lambda c=c: store.checkout(c, "WELCOME10") for c in carts])

    assert [status for status, _ in results].count(201) == 1
    assert error_codes(results) == ["coupon_already_redeemed"] * (len(carts) - 1)
    # The losers changed nothing: stock moved once and their carts are still open.
    moved = sum(p["inventory"] - store.inventory(p["id"]) for p in products)
    assert moved == 1
    open_carts = store.sql("SELECT count(*) AS n FROM carts WHERE status = 'open'")
    assert open_carts[0]["n"] == len(carts) - 1


def test_overlapping_carts_in_opposite_order_do_not_deadlock(store):
    first = store.product("Mechanical Keyboard")["id"]
    second = store.product("Wireless Mouse")["id"]
    carts = [store.cart({first: 1, second: 1} if i % 2 else {second: 1, first: 1})
             for i in range(CONCURRENCY)]

    results = run_together(*[lambda c=c: store.checkout(c) for c in carts])

    assert [status for status, _ in results] == [201] * CONCURRENCY


@pytest.mark.parametrize("attempt", range(5))
def test_cart_edit_racing_checkout_never_alters_what_was_charged(store, attempt):
    mouse = store.product("Wireless Mouse")
    cart = store.cart({mouse["id"]: 1})

    (checkout_status, order), (edit_status, edit) = run_together(
        lambda: store.checkout(cart),
        lambda: store.call("PUT", f"/carts/{cart['id']}/items/{mouse['id']}",
                           json={"quantity": 5}))

    if checkout_status == 201:  # checkout won: the edit must be refused
        assert (edit_status, edit["error"]["code"]) == (409, "cart_checked_out")
        assert order["items"][0]["quantity"] == 1
    else:  # edit won: the stale total must be refused, not silently charged
        assert (checkout_status, order["error"]["code"]) == (409, "price_changed")
        assert edit_status == 200
        assert store.inventory(mouse["id"]) == mouse["inventory"]
