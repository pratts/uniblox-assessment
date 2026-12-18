"""Product reads and existence checks."""

from .errors import ErrorCode, not_found


def list_products(conn):
    """All products with their price and available stock."""
    return conn.execute(
        "SELECT id AS product_id, name, price_cents AS unit_price_cents,"
        " inventory AS available_quantity"
        " FROM products ORDER BY id").fetchall()


def require_user(conn, user_id):
    """Raise 404 unless the user exists."""
    if not conn.execute("SELECT 1 FROM users WHERE id = %s", (user_id,)).fetchone():
        raise not_found(ErrorCode.USER_NOT_FOUND)


def require_product(conn, product_id):
    """Return the product's id and stock, or raise 404."""
    product = conn.execute(
        "SELECT id, inventory FROM products WHERE id = %s", (product_id,)).fetchone()
    if not product:
        raise not_found(ErrorCode.PRODUCT_NOT_FOUND)
    return product
