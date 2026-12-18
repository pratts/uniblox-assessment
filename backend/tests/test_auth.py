"""Who may call what. Every test here would pass an API that trusts the request body."""

import dataclasses
import time

import jwt
import pytest

from app import create_app

from .conftest import ADMIN_ID


@pytest.fixture
def secret(app):
    return app.config["STORE"].jwt_secret


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_versioned_paths_only(store):
    assert store.call("GET", "/products")[0] == 200
    response = store.app.test_client().get("/api/products", headers=bearer(store.token(1)))
    assert (response.status_code, response.get_json()["error"]["code"]) == (404, "not_found")


@pytest.mark.parametrize("path", ["/products", "/coupons", "/admin/report", "/admin/orders"])
def test_missing_token_is_unauthorized(store, path):
    status, body = store.call("GET", path, headers={})
    assert (status, body["error"]["code"]) == (401, "unauthorized")


@pytest.mark.filterwarnings("ignore:The HMAC key")
def test_bad_tokens_are_unauthorized(store, secret):
    now = int(time.time())
    good = {"sub": "5", "role": "admin", "exp": now + 600}
    tokens = {
        "wrong secret": jwt.encode(good, "x" * 40, algorithm="HS256"),
        "expired": jwt.encode({**good, "exp": now - 10}, secret, algorithm="HS256"),
        "no expiry": jwt.encode({k: v for k, v in good.items() if k != "exp"}, secret,
                                algorithm="HS256"),
        "no role": jwt.encode({k: v for k, v in good.items() if k != "role"}, secret,
                              algorithm="HS256"),
        "unknown role": jwt.encode({**good, "role": "root"}, secret, algorithm="HS256"),
        "non-numeric subject": jwt.encode({**good, "sub": "admin"}, secret, algorithm="HS256"),
        "unsigned": jwt.encode(good, None, algorithm="none"),
        "other algorithm": jwt.encode(good, secret, algorithm="HS512"),
        "garbage": "not-a-token",
    }
    for name, token in tokens.items():
        status, body = store.call("GET", "/admin/report", headers=bearer(token))
        assert (status, body["error"]["code"]) == (401, "unauthorized"), name
    assert store.call("GET", "/products", headers={"Authorization": "Basic abc"})[0] == 401


def test_a_customer_cannot_use_admin_apis(store):
    assert store.call("GET", "/admin/report", user=1)[1]["error"]["code"] == "forbidden"
    assert store.call("POST", "/admin/coupons", user=1)[0] == 403
    assert store.call("GET", "/admin/orders", user=1)[0] == 403
    assert store.call("GET", "/admin/report", user=ADMIN_ID)[0] == 200


def test_the_role_is_read_from_the_token_not_the_database(store, secret):
    # User 1 is a customer in the database. A token signed with the admin role is believed;
    # the role claim is the only thing the admin check looks at.
    token = jwt.encode({"sub": "1", "role": "admin", "exp": int(time.time()) + 60}, secret,
                       algorithm="HS256")
    assert store.call("GET", "/admin/report", headers=bearer(token))[0] == 200
    # And the admin user is only an admin while their token says so.
    token = store.token(ADMIN_ID, role="customer")
    assert store.call("GET", "/admin/report", headers=bearer(token))[0] == 403


def test_users_cannot_touch_each_others_carts_or_orders(store):
    mouse = store.product("Wireless Mouse")["id"]
    cart = store.cart({mouse: 1}, user_id=1)
    path = f"/carts/{cart['id']}"

    for method, suffix, payload in [
            ("GET", "", None), ("PUT", f"/items/{mouse}", {"quantity": 2}),
            ("DELETE", f"/items/{mouse}", None),
            ("POST", "/checkout", {"expected_subtotal_cents": 2499})]:
        status, body = store.call(method, path + suffix, user=2, json=payload)
        assert (status, body["error"]["code"]) == (404, "cart_not_found"), (method, suffix)
    assert store.call("GET", path)[1]["items"][0]["quantity"] == 1  # untouched

    _, order = store.checkout(cart)
    status, body = store.call("GET", f"/orders/{order['id']}", user=2)
    assert (status, body["error"]["code"]) == (404, "order_not_found")
    assert store.call("GET", f"/orders/{order['id']}", user=1)[0] == 200


def test_the_cart_owner_is_the_token_user(store):
    status, cart = store.call("POST", "/carts", user=3, json={"user_id": 1})
    assert (status, cart["user_id"]) == (201, 3)


@pytest.fixture
def open_app(app):
    """The same service with AUTH_ENABLED=false."""
    open_app = create_app(dataclasses.replace(app.config["STORE"], auth_enabled=False))
    yield open_app
    open_app.extensions["db_pool"].close()


def test_with_authentication_off_no_token_is_needed(open_app):
    client, base = open_app.test_client(), "/api/v1"
    assert client.get(f"{base}/products").status_code == 200
    assert client.get(f"{base}/admin/report").status_code == 200  # the caller is an admin
    assert client.get(f"{base}/products", headers=bearer("junk")).status_code == 200

    assert client.post(f"{base}/carts").get_json()["user_id"] == 1  # the default user
    cart = client.post(f"{base}/carts", headers={"X-User-Id": "2"}).get_json()
    assert cart["user_id"] == 2

    # Carts still belong to whoever the caller says they are.
    assert client.get(f"{base}/carts/{cart['id']}").status_code == 404
    assert client.get(f"{base}/carts/{cart['id']}", headers={"X-User-Id": "2"}).status_code == 200


@pytest.mark.parametrize("value", ["abc", "0", "-1", "1.5", ""])
def test_with_authentication_off_a_bad_user_header_is_rejected(open_app, value):
    response = open_app.test_client().get("/api/v1/products", headers={"X-User-Id": value})
    assert (response.status_code, response.get_json()["error"]["code"]) == (
        400, "validation_error")
