"""Cart rules: what may enter a cart and how edits behave."""

import pytest


def test_removing_an_item_is_idempotent(store, mouse):
    cart = store.cart({mouse["id"]: 1})
    path = f"/carts/{cart['id']}/items/{mouse['id']}"
    for _ in range(2):
        status, body = store.call("DELETE", path)
        assert (status, body["items"], body["subtotal_cents"]) == (200, [], 0)
    status, body = store.checkout(body)
    assert (status, body["error"]["code"]) == (409, "cart_empty")


@pytest.mark.parametrize("payload", [
    {}, {"quantity": 0}, {"quantity": -1}, {"quantity": 1.5}, {"quantity": "2"},
    {"quantity": True}, {"quantity": None}, {"quantity": 1, "price": 0}, [1],
])
def test_invalid_quantities_never_enter_a_cart(store, mouse, payload):
    cart = store.cart({})
    status, body = store.call("PUT", f"/carts/{cart['id']}/items/{mouse['id']}", json=payload)
    assert (status, body["error"]["code"]) == (400, "validation_error")
    assert store.call("GET", f"/carts/{cart['id']}")[1]["items"] == []
