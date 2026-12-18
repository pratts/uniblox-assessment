"""Order reads: one order, a user's order, or every order for administrators."""

from .errors import ErrorCode, not_found

# Fixed text only. Each query below is written out in full, with values passed as parameters,
# so nothing in this module builds SQL from variable input.
_ORDER_COLUMNS = """
    id, cart_id, user_id, coupon_code, coupon_percent, subtotal_cents,
    discount_cents, total_cents, created_at"""


def get(conn, order_id):
    """One order with its lines, or a 404."""
    orders = conn.execute(
        f"SELECT {_ORDER_COLUMNS} FROM orders WHERE id = %s", (order_id,)).fetchall()
    if not orders:
        raise not_found(ErrorCode.ORDER_NOT_FOUND)
    return _with_items(conn, orders)[0]


def get_owned(conn, user_id, order_id):
    """A user's own order; someone else's is reported as not found."""
    order = get(conn, order_id)
    if order["user_id"] != user_id:
        raise not_found(ErrorCode.ORDER_NOT_FOUND)
    return order


def list_all(conn, limit, offset):
    """Every order, oldest first, for administrators and for reconciling the report."""
    total = conn.execute("SELECT count(*) AS n FROM orders").fetchone()["n"]
    orders = conn.execute(
        f"SELECT {_ORDER_COLUMNS} FROM orders ORDER BY created_at, id LIMIT %s OFFSET %s",
        (limit, offset)).fetchall()
    return {"orders": _with_items(conn, orders), "total": total, "limit": limit,
            "offset": offset}


def _with_items(conn, orders):
    """Attach each order's lines: one extra query however many orders there are."""
    lines = conn.execute(
        "SELECT order_id, product_id, product_name AS name, unit_price_cents, quantity,"
        " line_total_cents FROM order_items WHERE order_id = ANY(%s)"
        " ORDER BY order_id, product_id", ([o["id"] for o in orders],)).fetchall()
    by_order = {order["id"]: [] for order in orders}
    for line in lines:
        by_order[line.pop("order_id")].append(line)
    for order in orders:
        order["created_at"] = order["created_at"].isoformat()
        order["items"] = by_order[order["id"]]
    return orders
