"""Starting the server must never change data that already exists."""

from app.db import init_db

from .conftest import Store


def test_an_empty_database_is_seeded_without_coupons(app):
    counts = Store(app).sql(
        "SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM products) AS products,"
        " (SELECT count(*) FROM coupons) AS coupons,"
        " (SELECT count(*) FROM users WHERE role = 'admin') AS admins")[0]
    assert counts == {"users": 5, "products": 5, "coupons": 0, "admins": 1}


def test_restarting_changes_nothing_that_exists(store, app):
    store.sql("UPDATE users SET role = 'customer' WHERE role = 'admin'")
    store.sql("UPDATE users SET role = 'admin' WHERE id = 2")
    store.sql("UPDATE products SET inventory = 1, price_cents = 7 WHERE name = 'Wireless Mouse'")
    store.sql("DELETE FROM coupons WHERE code = 'FESTIVE25'")
    before = {table: store.sql(f"SELECT * FROM {table} ORDER BY 1")
              for table in ("users", "products", "coupons")}

    init_db(app.extensions["db_pool"])  # what `make backend` runs on every start

    after = {table: store.sql(f"SELECT * FROM {table} ORDER BY 1") for table in before}
    assert after == before


def test_the_admin_order_list_has_an_index_to_serve_its_ordering(store):
    indexes = store.sql("SELECT indexdef FROM pg_indexes WHERE tablename = 'orders'")
    assert any("(created_at, id)" in row["indexdef"] for row in indexes)
