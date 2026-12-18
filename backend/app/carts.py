"""Carts: creating them, editing items, and the priced view of their lines."""

from . import catalog
from .errors import ApiError, ErrorCode, not_found


def create(conn, user_id):
    """Open a new, empty cart for an existing user and return its view."""
    catalog.require_user(conn, user_id)
    cart = conn.execute(
        "INSERT INTO carts (user_id) VALUES (%s) RETURNING id", (user_id,)).fetchone()
    return view(conn, user_id, cart["id"])


def find(conn, user_id, cart_id, *, lock=False):
    """Fetch one of the user's carts; someone else's cart is reported as not found.

    With lock=True, concurrent writers to this cart queue here.
    """
    query = "SELECT id, user_id, status FROM carts WHERE id = %s AND user_id = %s"
    cart = conn.execute(
        query + (" FOR UPDATE" if lock else ""), (cart_id, user_id)).fetchone()
    if not cart:
        raise not_found(ErrorCode.CART_NOT_FOUND)
    return cart


def _lock_open(conn, user_id, cart_id):
    if find(conn, user_id, cart_id, lock=True)["status"] != "open":
        raise ApiError(409, ErrorCode.CART_CHECKED_OUT, "A checked-out cart cannot be changed.")


def lines(conn, cart_id, *, lock_products=False):
    """Cart lines priced at the current product price.

    Products are locked in id order, so two checkouts sharing products cannot
    deadlock. NO KEY UPDATE still lets other carts reference the product.
    """
    query = (
        "SELECT p.id AS product_id, p.name, p.price_cents AS unit_price_cents,"
        " i.quantity, p.price_cents * i.quantity AS line_total_cents,"
        " p.inventory AS available_quantity"
        " FROM cart_items i JOIN products p ON p.id = i.product_id"
        " WHERE i.cart_id = %s ORDER BY p.id")
    if lock_products:
        query += " FOR NO KEY UPDATE OF p"
    return conn.execute(query, (cart_id,)).fetchall()


def subtotal(cart_lines):
    """Sum of the lines' totals, in cents."""
    return sum(line["line_total_cents"] for line in cart_lines)


def insufficient_stock(items):
    """The 409 error that lists each line asking for more than is in stock."""
    return ApiError(409, ErrorCode.INSUFFICIENT_STOCK, "Not enough inventory.", items=items)


def view(conn, user_id, cart_id):
    """The cart with priced lines, stock flags, subtotal and its order id (if checked out)."""
    cart = find(conn, user_id, cart_id)
    cart_lines = lines(conn, cart_id)
    for line in cart_lines:
        line["sufficient_stock"] = line["quantity"] <= line["available_quantity"]
    order = conn.execute("SELECT id FROM orders WHERE cart_id = %s", (cart_id,)).fetchone()
    return {**cart, "items": cart_lines, "subtotal_cents": subtotal(cart_lines),
            "order_id": order["id"] if order else None}


def set_item(conn, user_id, cart_id, product_id, quantity):
    """Add a product or change its quantity. Setting (not incrementing) is retry-safe."""
    _lock_open(conn, user_id, cart_id)
    product = catalog.require_product(conn, product_id)
    if quantity > product["inventory"]:
        raise insufficient_stock([{
            "product_id": product_id, "requested": quantity,
            "available": product["inventory"]}])
    conn.execute(
        "INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (%s, %s, %s)"
        " ON CONFLICT (cart_id, product_id) DO UPDATE SET quantity = EXCLUDED.quantity",
        (cart_id, product_id, quantity))
    return view(conn, user_id, cart_id)


def remove_item(conn, user_id, cart_id, product_id):
    """Remove a product from an open cart. Removing an absent product is a no-op."""
    _lock_open(conn, user_id, cart_id)
    conn.execute(
        "DELETE FROM cart_items WHERE cart_id = %s AND product_id = %s", (cart_id, product_id))
    return view(conn, user_id, cart_id)
