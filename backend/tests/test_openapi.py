"""openapi.yaml must describe the API that actually runs, not the one we meant to build."""

import re
import uuid
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

from app.auth import issue_token
from app.routes import API_PREFIX

SPEC_PATH = Path(__file__).resolve().parents[2] / "openapi.yaml"
METHODS = {"get", "put", "post", "delete"}


@pytest.fixture(scope="module")
def spec():
    return yaml.safe_load(SPEC_PATH.read_text())


def resolve(spec, ref_or_node):
    node = ref_or_node
    while isinstance(node, dict) and "$ref" in node:
        target = spec
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def response_schema(spec, method, path, status):
    operation = spec["paths"][path][method.lower()]
    assert str(status) in operation["responses"], f"{method} {path} -> {status} is undocumented"
    response = resolve(spec, operation["responses"][str(status)])
    return response.get("content", {}).get("application/json", {}).get("schema")


def violations(spec, schema, body):
    # Embedding the components lets "#/components/schemas/X" references resolve.
    validator = Draft202012Validator(
        {**schema, "components": spec["components"]},
        format_checker=Draft202012Validator.FORMAT_CHECKER)
    return [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
            for e in validator.iter_errors(body)]


def test_the_spec_is_valid_openapi(spec):
    validate(spec)
    assert spec["servers"][0]["url"].endswith(API_PREFIX)


def test_the_spec_and_the_routes_list_the_same_operations(app, spec):
    routes = {
        (method.lower(), re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", rule.rule.removeprefix(API_PREFIX)))
        for rule in app.url_map.iter_rules() if rule.rule.startswith(API_PREFIX)
        for method in rule.methods - {"HEAD", "OPTIONS"}}
    documented = {(method, path) for path, item in spec["paths"].items()
                  for method in item if method in METHODS}
    assert routes == documented


def test_every_example_matches_its_response_schema(spec):
    checked = 0
    for path, item in spec["paths"].items():
        for method in METHODS & item.keys():
            for status, response in item[method]["responses"].items():
                content = resolve(spec, response).get("content", {}).get("application/json", {})
                for name, example in content.get("examples", {}).items():
                    assert not violations(spec, content["schema"], example["value"]), (
                        method, path, status, name)
                    checked += 1
    assert checked >= 10


@pytest.fixture
def api(store, spec):
    """Call the API, and fail if the answer is not what the spec says it can be."""
    seen = set()

    def call(method, template, user=None, json=None, headers=None, **path_params):
        kwargs = {} if headers is None else {"headers": headers}
        status, body = store.call(
            method, template.format(**path_params), user=user, json=json, **kwargs)
        path = template.split("?")[0]  # the spec lists paths without their query strings
        schema = response_schema(spec, method, path, status)
        assert schema is not None, f"{method} {path} -> {status} has no body schema"
        assert not violations(spec, schema, body), (method, path, status, body)
        seen.add((method.lower(), path, str(status)))
        return status, body

    call.seen = seen
    return call


def test_every_documented_response_is_returned_exactly_as_described(store, spec, api):
    ids = {p["name"]: p["id"] for p in store.sql("SELECT id, name FROM products")}
    mouse, cable, mat = ids["Wireless Mouse"], ids["USB-C Cable"], ids["Limited Edition Desk Mat"]
    item, checkout = "/carts/{cart_id}/items/{product_id}", "/carts/{cart_id}/checkout"

    api("GET", "/products")
    _, cart = api("POST", "/carts")
    cid = cart["id"]
    api("GET", "/carts/{cart_id}", cart_id=cid)
    api("PUT", item, cart_id=cid, product_id=mouse, json={"quantity": 2})
    api("PUT", item, cart_id=cid, product_id=mouse, json={})
    api("PUT", item, cart_id=cid, product_id=999999, json={"quantity": 1})
    api("PUT", item, cart_id=cid, product_id=mat, json={"quantity": 4})
    api("DELETE", item, cart_id=cid, product_id=cable)
    api("GET", "/carts/{cart_id}", cart_id=uuid.uuid4())
    api("DELETE", item, cart_id=uuid.uuid4(), product_id=mouse)

    _, empty = api("POST", "/carts")
    api("POST", checkout, cart_id=empty["id"], json={"expected_subtotal_cents": 0})
    api("POST", checkout, cart_id=cid, json={"expected_subtotal_cents": 1})
    api("POST", checkout, cart_id=cid,
        json={"expected_subtotal_cents": 4998, "coupon_code": "NOPE"})
    api("POST", checkout, cart_id=cid, json={})
    status, order = api("POST", checkout, cart_id=cid,
                        json={"expected_subtotal_cents": 4998, "coupon_code": "WELCOME10"})
    assert status == 201
    assert api("POST", checkout, cart_id=cid, json={
        "expected_subtotal_cents": 4998, "coupon_code": "WELCOME10"})[0] == 200
    api("POST", checkout, cart_id=cid, json={"expected_subtotal_cents": 4998})
    api("PUT", item, cart_id=cid, product_id=mouse, json={"quantity": 1})
    api("DELETE", item, cart_id=cid, product_id=mouse)
    api("GET", "/orders/{order_id}", order_id=order["id"])
    api("GET", "/orders/{order_id}", order_id=uuid.uuid4())
    api("POST", checkout, cart_id=uuid.uuid4(), json={"expected_subtotal_cents": 0})

    api("POST", "/admin/coupons")  # one order so far: no milestone reached
    store.place_orders(4, cable)
    status, coupon = api("POST", "/admin/coupons")
    assert (status, coupon["milestone"]) == (201, 5)
    assert api("POST", "/admin/coupons")[0] == 200
    api("GET", "/coupons")
    api("POST", checkout, user=2, cart_id=store.cart({cable: 1}, user_id=2)["id"], json={
        "expected_subtotal_cents": 999, "coupon_code": "WELCOME10"})  # already redeemed
    api("GET", "/admin/orders")
    api("GET", "/admin/orders?limit=0")
    api("GET", "/admin/report")
    api("POST", "/admin/coupons", user=1)
    api("GET", "/admin/orders", user=1)
    api("GET", "/admin/report", user=1)

    ghost = {"Authorization": "Bearer " + issue_token(
        store.app.config["STORE"].jwt_secret, 999, "customer", 60)}
    api("POST", "/carts", headers=ghost)

    for path, item_ in spec["paths"].items():  # no token: every operation answers 401
        for method in METHODS & item_.keys():
            api(method, path, headers={}, cart_id=cid, product_id=mouse, order_id=cid)

    documented = {(method, path, status) for path, item_ in spec["paths"].items()
                  for method in METHODS & item_.keys() for status in item_[method]["responses"]}
    assert api.seen == documented, {
        "documented but never returned": sorted(documented - api.seen),
        "returned but undocumented": sorted(api.seen - documented)}
