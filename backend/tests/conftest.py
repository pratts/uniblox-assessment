import os
import threading
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import create_app
from app.auth import issue_token
from app.config import Config
from app.db import init_db

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://store:store@127.0.0.1:5433/store_test")
CONCURRENCY = 8
TEST_SECRET = "test-secret-0123456789-abcdefghijklmnopqrstuv"
ADMIN_ID = 5  # Elif Kaya in the seed data
V1 = "/api/v1"


def _ensure_test_database():
    name = conninfo_to_dict(TEST_DATABASE_URL)["dbname"]
    # The suite drops every table, so refuse to run against anything else.
    if not name.endswith("_test"):
        pytest.exit(f"Refusing to wipe database {name!r}: its name must end in _test.")
    admin = make_conninfo(TEST_DATABASE_URL, dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(name)))


@pytest.fixture(scope="session")
def app():
    _ensure_test_database()
    app = create_app(Config(database_url=TEST_DATABASE_URL, coupon_every_n_orders=5,
                            coupon_percent=10, db_pool_max=CONCURRENCY + 2,
                            auth_enabled=True, jwt_secret=TEST_SECRET))
    yield app
    app.extensions["db_pool"].close()


@pytest.fixture(autouse=True)
def fresh_database(app):
    pool = app.extensions["db_pool"]
    with pool.connection() as conn:
        conn.execute(
            "DROP TABLE IF EXISTS order_items, orders, cart_items, carts, coupons,"
            " products, users CASCADE")
    init_db(pool)


class Store:
    """Small helper over the HTTP API so tests read as business scenarios."""

    def __init__(self, app):
        self.app = app

    def token(self, user_id, role=None):
        """A valid token for the user; `role` overrides the one stored in the database."""
        role = role or self.sql("SELECT role FROM users WHERE id = %s", user_id)[0]["role"]
        return issue_token(self.app.config["STORE"].jwt_secret, user_id, role, 3600)

    def call(self, method, path, user=None, **kwargs):
        """Call the API as `user` (default: customer 1, or the admin for /admin paths).

        Pass `headers=` to send something other than a valid token.
        """
        user = user or (ADMIN_ID if path.startswith("/admin") else 1)
        kwargs.setdefault("headers", {"Authorization": f"Bearer {self.token(user)}"})
        response = self.app.test_client().open(f"{V1}{path}", method=method, **kwargs)
        return response.status_code, response.get_json()

    def sql(self, query, *params):
        with self.app.extensions["db_pool"].connection() as conn:
            cursor = conn.execute(query, params)
            return cursor.fetchall() if cursor.description else None

    def product(self, name):
        return self.sql("SELECT * FROM products WHERE name = %s", name)[0]

    def inventory(self, product_id):
        return self.sql("SELECT inventory FROM products WHERE id = %s", product_id)[0]["inventory"]

    def cart(self, items, user_id=1):
        """Create a cart holding {product_id: quantity} and return its view."""
        _, cart = self.call("POST", "/carts", user=user_id)
        for product_id, quantity in items.items():
            status, cart = self.call(
                "PUT", f"/carts/{cart['id']}/items/{product_id}", user=user_id,
                json={"quantity": quantity})
            assert status == 200, cart
        return cart

    def checkout(self, cart, coupon_code=None, expected=None):
        body = {"expected_subtotal_cents":
                cart["subtotal_cents"] if expected is None else expected}
        if coupon_code:
            body["coupon_code"] = coupon_code
        return self.call("POST", f"/carts/{cart['id']}/checkout", user=cart["user_id"], json=body)

    def place_orders(self, count, product_id):
        for _ in range(count):
            status, order = self.checkout(self.cart({product_id: 1}))
            assert status == 201, order


@pytest.fixture
def store(app):
    """A Store over a freshly seeded database, plus two coupons for tests that need one.

    The coupons are test data only: the shipped seed contains none (see test_startup.py).
    """
    store = Store(app)
    store.sql("INSERT INTO coupons (code, percent) VALUES ('WELCOME10', 10), ('FESTIVE25', 25)")
    return store


def run_together(*calls):
    """Start every call at the same moment and return their results in order."""
    barrier = threading.Barrier(len(calls))

    def run(call):
        barrier.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as executor:
        return list(executor.map(run, calls))


def error_codes(results):
    return sorted(body["error"]["code"] for status, body in results if status >= 400)


@pytest.fixture
def mouse(store):
    return store.product("Wireless Mouse")
