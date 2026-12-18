"""The error codes in the code, openapi.yaml and API.md must stay one list."""

import re
from pathlib import Path

import pytest
import yaml

from app.errors import ApiError, ErrorCode

ROOT = Path(__file__).resolve().parents[2]


def _documented_in_openapi():
    spec = yaml.safe_load((ROOT / "openapi.yaml").read_text())
    schema = spec["components"]["schemas"]["ErrorResponse"]
    return set(schema["properties"]["error"]["properties"]["code"]["enum"])


def test_openapi_lists_exactly_the_codes_the_code_can_return():
    in_code = {code.value for code in ErrorCode}
    assert _documented_in_openapi() == in_code


def test_api_md_mentions_every_code_the_api_returns():
    rows = [line for line in (ROOT / "API.md").read_text().splitlines()
            if re.match(r"\| \d{3}\s+\|", line)]  # the error table: "| 409 | `code` | ..."
    documented = {code for row in rows for code in re.findall(r"`([a-z_]+)`", row.split("|")[2])}
    assert documented == {code.value for code in ErrorCode}


def test_every_code_literal_in_the_source_is_an_enum_member():
    """No module may invent a code by writing a string: use ErrorCode."""
    literal = re.compile(r"ApiError\(\s*\d+,\s*[\"']")
    offenders = [path.name for path in (ROOT / "backend" / "app").glob("*.py")
                 if literal.search(path.read_text())]
    assert offenders == []


def test_an_unlisted_code_cannot_be_raised():
    with pytest.raises(ValueError):
        ApiError(400, "made_up_code", "x")


def test_an_unlisted_http_error_keeps_the_framework_name(app):
    from werkzeug.exceptions import ImATeapot

    with app.test_request_context():
        response, status, _ = app.handle_user_exception(ImATeapot())
    assert status == 418
    assert response.get_json()["error"]["code"] == "i_m_a_teapot"


def test_framework_errors_use_listed_codes(store):
    assert store.call("GET", "/nowhere")[1]["error"]["code"] == "not_found"
    assert store.call("DELETE", "/products")[1]["error"]["code"] == "method_not_allowed"
