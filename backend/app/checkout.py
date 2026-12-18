"""Turns an open cart into an order inside a single database transaction.

Lock order is always cart, then products by id, then coupon.
"""

from . import carts, coupons, orders
from .errors import ApiError, ErrorCode


def checkout(conn, user_id, cart_id, expected_subtotal_cents, coupon_code=None):
    """Return (order, created). `created` is False when this replays a past success."""
    code = coupons.normalize(coupon_code)
    cart = carts.find(conn, user_id, cart_id, lock=True)
    if cart["status"] != "open":
        return _replay(conn, cart_id, expected_subtotal_cents, code), False

    cart_lines = carts.lines(conn, cart_id, lock_products=True)
    subtotal = _validate(cart_lines, expected_subtotal_cents)
    coupon = coupons.lock_redeemable(conn, code) if code else None
    order_id = _place_order(conn, cart, cart_lines, subtotal, coupon)
    return orders.get(conn, order_id), True


def _replay(conn, cart_id, expected_subtotal_cents, code):
    """A cart is its own idempotency key: the same request gets the same order."""
    order = conn.execute(
        "SELECT id, coupon_code, subtotal_cents FROM orders WHERE cart_id = %s",
        (cart_id,)).fetchone()
    if order is None:  # cannot happen through the API; only a manual edit leaves this state
        raise ApiError(500, ErrorCode.INTERNAL_ERROR,
                       "Cart is marked checked out but has no order.")
    if (order["coupon_code"], order["subtotal_cents"]) != (code, expected_subtotal_cents):
        raise ApiError(409, ErrorCode.CART_ALREADY_CHECKED_OUT,
                       "Cart was checked out with different parameters.",
                       order_id=order["id"])
    return orders.get(conn, order["id"])


def _validate(cart_lines, expected_subtotal_cents):
    if not cart_lines:
        raise ApiError(409, ErrorCode.CART_EMPTY, "Cannot check out an empty cart.")
    short = [
        {"product_id": line["product_id"], "requested": line["quantity"],
         "available": line["available_quantity"]}
        for line in cart_lines if line["quantity"] > line["available_quantity"]]
    if short:
        raise carts.insufficient_stock(short)
    subtotal = carts.subtotal(cart_lines)
    if subtotal != expected_subtotal_cents:
        raise ApiError(409, ErrorCode.PRICE_CHANGED,
                       "The cart total differs from what you confirmed.",
                       expected_subtotal_cents=expected_subtotal_cents,
                       current_subtotal_cents=subtotal)
    return subtotal


def _place_order(conn, cart, cart_lines, subtotal, coupon):
    discount = coupons.discount_for(subtotal, coupon["percent"]) if coupon else 0
    order_id = conn.execute(
        "INSERT INTO orders (cart_id, user_id, coupon_id, coupon_code, coupon_percent,"
        " subtotal_cents, discount_cents, total_cents)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (cart["id"], cart["user_id"],
         coupon["id"] if coupon else None,
         coupon["code"] if coupon else None,
         coupon["percent"] if coupon else None,
         subtotal, discount, subtotal - discount)).fetchone()["id"]
    _record_items(conn, order_id, cart_lines)
    _take_stock(conn, cart_lines)
    conn.execute("UPDATE carts SET status = 'checked_out' WHERE id = %s", (cart["id"],))
    return order_id


def _column(cart_lines, key):
    return [line[key] for line in cart_lines]


def _record_items(conn, order_id, cart_lines):
    """One statement for all lines, however many the cart has."""
    conn.execute(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price_cents,"
        " quantity, line_total_cents)"
        " SELECT %s, * FROM unnest(%s::bigint[], %s::text[], %s::bigint[], %s::int[],"
        " %s::bigint[])",
        (order_id, *(_column(cart_lines, key) for key in (
            "product_id", "name", "unit_price_cents", "quantity", "line_total_cents"))))


def _take_stock(conn, cart_lines):
    """Rows are already locked by carts.lines; CHECK (inventory >= 0) is the backstop."""
    conn.execute(
        "UPDATE products p SET inventory = p.inventory - l.quantity"
        " FROM unnest(%s::bigint[], %s::int[]) AS l(product_id, quantity)"
        " WHERE p.id = l.product_id",
        (_column(cart_lines, "product_id"), _column(cart_lines, "quantity")))

