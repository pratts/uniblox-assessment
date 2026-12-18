"""The error envelope: ApiError, the ErrorCode list and the Flask handlers."""

import logging
import re
from contextlib import suppress
from enum import Enum

from flask import jsonify
from psycopg.errors import LockNotAvailable, QueryCanceled
from psycopg_pool import PoolTimeout
from werkzeug.exceptions import HTTPException


class ErrorCode(str, Enum):
    """Every `error.code` the API can return: the one list that openapi.yaml and API.md follow."""

    VALIDATION_ERROR = "validation_error"
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    USER_NOT_FOUND = "user_not_found"
    PRODUCT_NOT_FOUND = "product_not_found"
    CART_NOT_FOUND = "cart_not_found"
    ORDER_NOT_FOUND = "order_not_found"
    INSUFFICIENT_STOCK = "insufficient_stock"
    CART_CHECKED_OUT = "cart_checked_out"
    CART_EMPTY = "cart_empty"
    PRICE_CHANGED = "price_changed"
    COUPON_ALREADY_REDEEMED = "coupon_already_redeemed"
    CART_ALREADY_CHECKED_OUT = "cart_already_checked_out"
    NO_ELIGIBLE_MILESTONE = "no_eligible_milestone"
    COUPON_INVALID = "coupon_invalid"
    SERVICE_BUSY = "service_busy"
    INTERNAL_ERROR = "internal_error"
    # Produced from the framework's own HTTP errors (see handle_http_error).
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    REQUEST_ENTITY_TOO_LARGE = "request_entity_too_large"


class ApiError(Exception):
    """A failure the client can act on; `code` is the stable, machine-readable part."""

    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status = status
        self.code = ErrorCode(code).value  # an unlisted code fails here, not in production
        self.message = message
        self.details = details


def not_found(code):
    """A 404 for one kind of resource, e.g. not_found(ErrorCode.CART_NOT_FOUND)."""
    resource = ErrorCode(code).value.removesuffix("_not_found")
    return ApiError(404, code, f"{resource.capitalize()} not found.")


def _response(status, code, message, details=None, headers=None):
    body = jsonify(error={"code": code, "message": message, "details": details or {}})
    return body, status, headers or {}


def register_error_handlers(app):
    """Turn every failure into the standard JSON error envelope."""
    @app.errorhandler(ApiError)
    def handle_api_error(error):
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
        return _response(error.status, error.code, error.message, error.details, headers)

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        name = re.sub(r"\W+", "_", error.name.lower()).strip("_")
        with suppress(ValueError):  # an HTTP error we have not listed keeps the framework's name
            name = ErrorCode(name).value
        return _response(error.code, name, error.description)

    @app.errorhandler(PoolTimeout)
    def handle_pool_timeout(error):
        return _response(
            503, ErrorCode.SERVICE_BUSY.value, "No database connection available; retry.")

    @app.errorhandler(LockNotAvailable)
    @app.errorhandler(QueryCanceled)
    def handle_database_timeout(error):
        # lock_timeout or statement_timeout fired; the transaction rolled back, so retry is safe.
        return _response(503, ErrorCode.SERVICE_BUSY.value,
                         "The database was too busy to finish the request; retry.")

    @app.errorhandler(Exception)
    def handle_unexpected(error):
        logging.getLogger(__name__).exception("Unhandled error")
        return _response(500, ErrorCode.INTERNAL_ERROR.value, "Unexpected server error.")
