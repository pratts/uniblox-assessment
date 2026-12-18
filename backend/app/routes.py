"""HTTP layer: parse the request, run one transaction, shape the response."""

from functools import wraps

from flask import Blueprint, current_app, jsonify

from . import auth, carts, catalog, checkout, coupons, orders, reports
from .db import transaction
from .validation import integer, json_body, optional_string, query_int

API_PREFIX = "/api/v1"

# With authentication on, every route needs a valid token and every admin route also needs
# the admin role. With it off, the same hooks supply a default administrator.
api = Blueprint("api", __name__, url_prefix=API_PREFIX)
api.before_request(auth.authenticate)
admin = Blueprint("admin", __name__, url_prefix=f"{API_PREFIX}/admin")
admin.before_request(auth.authenticate)
admin.before_request(auth.require_admin)


def in_transaction(*, as_user=False, snapshot=False):
    """Run a view inside one database transaction.

    The view receives the connection first and, with as_user=True, the caller's user id
    next, followed by the URL parameters. snapshot=True makes it a read-only snapshot.
    """
    def decorate(view):
        @wraps(view)
        def wrapper(**url_params):
            with transaction(snapshot=snapshot) as conn:
                args = (conn, auth.current_user_id()) if as_user else (conn,)
                return view(*args, **url_params)
        return wrapper
    return decorate


@api.get("/products")
@in_transaction(snapshot=True)
def list_products(conn):
    """All products."""
    return jsonify(products=catalog.list_products(conn))


@api.get("/coupons")
@in_transaction(snapshot=True)
def list_my_coupons(conn):
    """Coupons that nobody has used yet."""
    return jsonify(coupons=coupons.list_available(conn))


@api.post("/carts")
@in_transaction(as_user=True)
def create_cart(conn, user_id):
    """Open a cart for the caller."""
    return jsonify(carts.create(conn, user_id)), 201


@api.get("/carts/<uuid:cart_id>")
@in_transaction(as_user=True, snapshot=True)
def get_cart(conn, user_id, cart_id):
    """The caller's cart."""
    return jsonify(carts.view(conn, user_id, cart_id))


@api.put("/carts/<uuid:cart_id>/items/<int:product_id>")
@in_transaction(as_user=True)
def set_cart_item(conn, user_id, cart_id, product_id):
    """Set a product's quantity in the caller's cart."""
    quantity = integer(json_body(required=["quantity"]), "quantity", minimum=1)
    return jsonify(carts.set_item(conn, user_id, cart_id, product_id, quantity))


@api.delete("/carts/<uuid:cart_id>/items/<int:product_id>")
@in_transaction(as_user=True)
def remove_cart_item(conn, user_id, cart_id, product_id):
    """Remove a product from the caller's cart."""
    return jsonify(carts.remove_item(conn, user_id, cart_id, product_id))


@api.post("/carts/<uuid:cart_id>/checkout")
@in_transaction(as_user=True)
def checkout_cart(conn, user_id, cart_id):
    """Turn the cart into an order; a repeat of the same request returns the same order."""
    body = json_body(required=["expected_subtotal_cents"], optional=["coupon_code"])
    expected = integer(body, "expected_subtotal_cents", minimum=0)
    code = optional_string(body, "coupon_code")
    order, created = checkout.checkout(conn, user_id, cart_id, expected, code)
    return jsonify(order), 201 if created else 200


@api.get("/orders/<uuid:order_id>")
@in_transaction(as_user=True, snapshot=True)
def get_order(conn, user_id, order_id):
    """One of the caller's own orders."""
    return jsonify(orders.get_owned(conn, user_id, order_id))


@admin.post("/coupons")
@in_transaction()
def generate_coupon(conn):
    """Admin: issue the coupon for the next milestone, or return the existing one."""
    config = current_app.config["STORE"]
    coupon, created = coupons.generate(conn, config.coupon_every_n_orders, config.coupon_percent)
    return jsonify(coupon), 201 if created else 200


@admin.get("/orders")
@in_transaction(snapshot=True)
def list_orders(conn):
    """Admin: every order, oldest first, with paging."""
    limit = query_int("limit", default=100, minimum=1, maximum=500)
    offset = query_int("offset", default=0, minimum=0, maximum=10**9)
    return jsonify(orders.list_all(conn, limit, offset))


@admin.get("/report")
@in_transaction(snapshot=True)
def report(conn):
    """Admin: totals, sales, inventory and coupon status from one snapshot."""
    return jsonify(reports.summary(conn))
