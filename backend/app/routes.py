"""HTTP layer: parse the request, run one transaction, shape the response."""

from functools import wraps

from flask import Blueprint, current_app, jsonify

from . import auth, catalog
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
