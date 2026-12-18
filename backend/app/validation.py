"""Request validation helpers; every failure is a 400 `validation_error`."""

from flask import request

from .errors import ApiError, ErrorCode


def invalid(message, **details):
    """A 400 error with the standard `validation_error` code."""
    return ApiError(400, ErrorCode.VALIDATION_ERROR, message, **details)


def json_body(*, required=(), optional=()):
    """Return the JSON object body, rejecting missing and unknown fields.

    Unknown fields are errors so that a typo such as "cupon_code" cannot
    silently check out without the discount.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise invalid("Request body must be a JSON object.")
    missing = sorted(set(required) - body.keys())
    unknown = sorted(body.keys() - set(required) - set(optional))
    if missing or unknown:
        raise invalid("Missing or unknown fields.", missing=missing, unknown=unknown)
    return body


def integer(body, field, *, minimum):
    """A required integer field at or above `minimum`; booleans do not count."""
    value = body[field]
    # bool is a subclass of int, so it needs its own check.
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise invalid(f"{field} must be an integer >= {minimum}.", field=field)
    return value


def query_int(name, *, default, minimum, maximum):
    """An optional integer query parameter within [minimum, maximum]."""
    raw = request.args.get(name)
    if raw is None:
        return default
    if not raw.isdecimal() or not minimum <= int(raw) <= maximum:
        raise invalid(f"{name} must be an integer from {minimum} to {maximum}.", field=name)
    return int(raw)


def optional_string(body, field):
    """An optional, non-empty string field; surrounding spaces are trimmed."""
    value = body.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise invalid(f"{field} must be a non-empty string.", field=field)
    return value.strip()
