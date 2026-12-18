"""The admin report, derived from orders and coupons."""

from . import catalog


def summary(conn):
    """Store totals derived entirely from orders and coupons; nothing is cached.

    Call inside transaction(snapshot=True) so that every query sees the same state.
    """
    totals = conn.execute(
        "SELECT count(*) AS total_orders,"
        " coalesce(sum(subtotal_cents), 0)::bigint AS gross_revenue_cents,"
        " coalesce(sum(discount_cents), 0)::bigint AS total_discount_cents,"
        " coalesce(sum(total_cents), 0)::bigint AS net_revenue_cents"
        " FROM orders").fetchone()
    products = conn.execute(
        "SELECT i.product_id, p.name, sum(i.quantity)::bigint AS quantity"
        " FROM order_items i JOIN products p ON p.id = i.product_id"
        " GROUP BY i.product_id, p.name ORDER BY i.product_id").fetchall()
    coupons = conn.execute(
        "SELECT c.code, c.percent, c.milestone, o.id AS redeemed_order_id,"
        " u.id AS redeemed_user_id, u.name AS redeemed_user_name"
        " FROM coupons c LEFT JOIN orders o ON o.coupon_id = c.id"
        " LEFT JOIN users u ON u.id = o.user_id ORDER BY c.id").fetchall()
    inventory = catalog.list_products(conn)
    redeemed = sum(1 for c in coupons if c["redeemed_order_id"])
    return {
        **totals,
        "purchased_by_product": products,
        "inventory": inventory,
        "coupons": {"generated": len(coupons), "available": len(coupons) - redeemed,
                    "redeemed": redeemed, "items": coupons},
    }
