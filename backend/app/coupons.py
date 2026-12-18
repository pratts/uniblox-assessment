"""Coupons: discount arithmetic, redemption checks and admin generation."""

import secrets

from .errors import ApiError, ErrorCode


def discount_for(subtotal_cents, percent):
    """Percentage of the subtotal in whole cents, rounding half up.

    Integer arithmetic only; for percent <= 100 the result never exceeds the subtotal.
    """
    return (subtotal_cents * percent + 50) // 100


def normalize(code):
    """Coupon codes are case-insensitive; store and compare them upper-case."""
    return code.upper() if code else None


def list_available(conn):
    """Unused coupons. A listing only: checkout locks and verifies the one chosen."""
    return conn.execute(
        "SELECT c.code, c.percent FROM coupons c"
        " WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.coupon_id = c.id)"
        " ORDER BY c.percent DESC, c.id").fetchall()


def lock_redeemable(conn, code):
    """Lock the coupon until the transaction ends, then confirm nobody has used it.

    A competing checkout waits on the lock. The redemption query runs as a new
    statement, so it sees the order that the winner committed.
    """
    coupon = conn.execute(
        "SELECT id, code, percent FROM coupons WHERE code = %s FOR UPDATE", (code,)).fetchone()
    if not coupon:
        raise ApiError(422, ErrorCode.COUPON_INVALID, "Coupon code does not exist.")
    if conn.execute("SELECT 1 FROM orders WHERE coupon_id = %s", (coupon["id"],)).fetchone():
        raise ApiError(409, ErrorCode.COUPON_ALREADY_REDEEMED, "Coupon has already been used.")
    return coupon


def generate(conn, every_n, percent):
    """Administrator request. Returns (coupon, created).

    Issues the coupon for the smallest reached milestone (a multiple of `every_n` up to the
    orders placed) that has none, so a changed `every_n` cannot skip one. When every reached
    milestone already has its coupon, returns the most recent one instead of making another.
    Only when no milestone has been reached at all is there nothing to return.
    """
    # Callers take turns, so two requests cannot both pick the same milestone.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('coupon_generation'))")
    orders_placed = conn.execute("SELECT count(*) AS n FROM orders").fetchone()["n"]
    unrewarded = conn.execute(
        "SELECT m AS milestone FROM generate_series(%s::int, %s::int, %s::int) AS m"
        " WHERE NOT EXISTS (SELECT 1 FROM coupons c WHERE c.milestone = m)"
        " ORDER BY m LIMIT 1", (every_n, orders_placed, every_n)).fetchone()
    if unrewarded:
        next_milestone = unrewarded["milestone"]
        coupon = conn.execute(
            "INSERT INTO coupons (code, percent, milestone) VALUES (%s, %s, %s)"
            " RETURNING code, percent, milestone",
            (f"SAVE-{secrets.token_hex(5).upper()}", percent, next_milestone)).fetchone()
        return {**coupon, "message": f"Coupon generated for milestone {next_milestone}."}, True
    coupon = conn.execute(
        "SELECT code, percent, milestone FROM coupons WHERE milestone IS NOT NULL"
        " ORDER BY milestone DESC LIMIT 1").fetchone()
    if not coupon:
        raise ApiError(409, ErrorCode.NO_ELIGIBLE_MILESTONE, "No order milestone has been reached.",
                       orders_placed=orders_placed,
                       next_milestone=(orders_placed // every_n + 1) * every_n)
    message = f"A coupon was already generated for milestone {coupon['milestone']}."
    return {**coupon, "message": message}, False

