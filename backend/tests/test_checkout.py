"""Checkout: one order per cart, safe retries and failures that leave nothing behind."""

import uuid

from app import checkout as checkout_module


def test_retry_replays_the_order_and_a_different_request_conflicts(store, mouse):
    cart = store.cart({mouse["id"]: 2})
    first_status, first = store.checkout(cart, "welcome10")  # codes are case-insensitive

    assert first_status == 201
    assert store.checkout(cart, "WELCOME10") == (200, first)

    status, body = store.checkout(cart, "FESTIVE25")
    assert (status, body["error"]["code"]) == (409, "cart_already_checked_out")
    assert body["error"]["details"]["order_id"] == first["id"]
    assert store.inventory(mouse["id"]) == mouse["inventory"] - 2


def test_failed_checkout_does_not_consume_the_coupon(store):
    mat = store.product("Limited Edition Desk Mat")
    cart = store.cart({mat["id"]: 3})
    store.sql("UPDATE products SET inventory = 1 WHERE id = %s", mat["id"])

    status, body = store.checkout(cart, "WELCOME10")
    assert (status, body["error"]["code"]) == (409, "insufficient_stock")

    _, cart = store.call("PUT", f"/carts/{cart['id']}/items/{mat['id']}", json={"quantity": 1})
    status, order = store.checkout(cart, "WELCOME10")
    assert (status, order["coupon_code"]) == (201, "WELCOME10")


def test_crash_after_writes_rolls_everything_back(store, mouse, monkeypatch):
    cart = store.cart({mouse["id"]: 1})
    real_place_order = checkout_module._place_order

    def place_then_crash(*args):
        real_place_order(*args)
        raise RuntimeError("simulated failure just before commit")

    monkeypatch.setattr(checkout_module, "_place_order", place_then_crash)
    status, body = store.checkout(cart, "WELCOME10")
    assert (status, body["error"]["code"]) == (500, "internal_error")
    assert store.inventory(mouse["id"]) == mouse["inventory"]
    assert store.sql("SELECT count(*) AS n FROM orders")[0]["n"] == 0

    monkeypatch.undo()
    assert store.checkout(cart, "WELCOME10")[0] == 201


def test_price_change_must_be_confirmed_and_orders_keep_their_snapshot(store, mouse):
    cart = store.cart({mouse["id"]: 1})
    store.sql("UPDATE products SET price_cents = 3000 WHERE id = %s", mouse["id"])

    status, body = store.checkout(cart)
    assert (status, body["error"]["code"]) == (409, "price_changed")
    assert body["error"]["details"]["current_subtotal_cents"] == 3000

    _, cart = store.call("GET", f"/carts/{cart['id']}")
    _, order = store.checkout(cart)
    store.sql("UPDATE products SET price_cents = 1, name = 'Renamed' WHERE id = %s", mouse["id"])

    _, stored = store.call("GET", f"/orders/{order['id']}")
    assert stored["total_cents"] == 3000
    assert (stored["items"][0]["name"], stored["items"][0]["unit_price_cents"]) == (
        "Wireless Mouse", 3000)


def test_errors_are_distinguishable(store, mouse):
    cart = store.cart({mouse["id"]: 1})
    base = f"/carts/{cart['id']}"
    cases = [
        ("PUT", f"{base}/items/999999", {"quantity": 1}, 404, "product_not_found"),
        ("PUT", f"{base}/items/{10**30}", {"quantity": 1}, 404, "product_not_found"),
        ("PUT", f"{base}/items/{mouse['id']}", {"quantity": 10**30}, 409, "insufficient_stock"),
        ("GET", f"/carts/{uuid.uuid4()}", None, 404, "cart_not_found"),
        ("GET", f"/orders/{uuid.uuid4()}", None, 404, "order_not_found"),
        ("POST", f"{base}/checkout", {}, 400, "validation_error"),
        ("POST", f"{base}/checkout",
         {"expected_subtotal_cents": 2499, "cupon_code": "WELCOME10"}, 400, "validation_error"),
        # A NUL character cannot be stored by Postgres, so it is refused up front.
        ("POST", f"{base}/checkout",
         {"expected_subtotal_cents": 2499, "coupon_code": "SAVE\u0000"}, 400, "validation_error"),
        ("POST", f"{base}/checkout",
         {"expected_subtotal_cents": 2499, "coupon_code": "NOPE"}, 422, "coupon_invalid"),
        ("PATCH", base, None, 405, "method_not_allowed"),
    ]
    for method, path, payload, expected_status, code in cases:
        status, body = store.call(method, path, json=payload)
        assert (status, body["error"]["code"]) == (expected_status, code), (method, path, body)


def test_a_checked_out_cart_without_an_order_is_reported_not_crashed(store):
    cart = store.cart({1: 1})
    store.sql("UPDATE carts SET status = 'checked_out' WHERE id = %s", cart["id"])
    status, body = store.checkout(cart)
    assert status == 500
    assert body["error"]["code"] == "internal_error"
    assert "no order" in body["error"]["message"]
