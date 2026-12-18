"""Administrator views: the order list and the report must agree."""

import pytest


def test_report_reconciles_with_orders_and_is_read_only(store, mouse):
    cable = store.product("USB-C Cable")
    _, discounted = store.checkout(
        store.cart({mouse["id"]: 2, cable["id"]: 1}), "FESTIVE25")
    _, plain = store.checkout(store.cart({cable["id"]: 3}))
    store.checkout(store.cart({mouse["id"]: 1}), "NOPE")  # failed: must not be counted

    _, report = store.call("GET", "/admin/report")

    orders = [discounted, plain]
    assert report["total_orders"] == 2
    assert report["gross_revenue_cents"] == sum(o["subtotal_cents"] for o in orders)
    assert report["total_discount_cents"] == sum(o["discount_cents"] for o in orders)
    assert report["net_revenue_cents"] == sum(o["total_cents"] for o in orders)
    assert {p["name"]: p["quantity"] for p in report["purchased_by_product"]} == {
        "Wireless Mouse": 2, "USB-C Cable": 4}
    counts = {k: report["coupons"][k] for k in ("generated", "available", "redeemed")}
    assert counts == {"generated": 2, "available": 1, "redeemed": 1}
    used_by = {c["code"]: (c["redeemed_user_id"], c["redeemed_user_name"])
               for c in report["coupons"]["items"]}
    assert used_by == {"FESTIVE25": (1, "Asha Rao"), "WELCOME10": (None, None)}
    stock = {p["name"]: p["available_quantity"] for p in report["inventory"]}
    assert stock["Wireless Mouse"] == mouse["inventory"] - 2
    assert stock["USB-C Cable"] == cable["inventory"] - 4
    assert store.call("GET", "/admin/report") == (200, report)


def test_the_admin_order_list_reconciles_with_the_report(store, mouse):
    cable = store.product("USB-C Cable")["id"]
    store.checkout(store.cart({mouse["id"]: 2, cable: 1}, user_id=2), "FESTIVE25")
    store.checkout(store.cart({cable: 3}, user_id=3))
    store.checkout(store.cart({mouse["id"]: 1}, user_id=1), "welcome10")
    assert store.checkout(store.cart({mouse["id"]: 1}), "NOPE")[0] == 422  # failed: not counted

    orders, offset = [], 0
    while True:  # page through, two at a time
        status, page = store.call("GET", f"/admin/orders?limit=2&offset={offset}")
        assert status == 200
        orders += page["orders"]
        offset += 2
        if offset >= page["total"]:
            break
    assert store.call("GET", "/admin/orders")[1]["orders"] == orders  # one request, same orders
    _, report = store.call("GET", "/admin/report")

    assert page["total"] == len(orders) == report["total_orders"] == 3
    assert report["gross_revenue_cents"] == sum(o["subtotal_cents"] for o in orders)
    assert report["total_discount_cents"] == sum(o["discount_cents"] for o in orders)
    assert report["net_revenue_cents"] == sum(o["total_cents"] for o in orders)
    sold = {}
    for order in orders:
        assert sum(i["line_total_cents"] for i in order["items"]) == order["subtotal_cents"]
        assert order["total_cents"] == order["subtotal_cents"] - order["discount_cents"]
        for item in order["items"]:
            sold[item["product_id"]] = sold.get(item["product_id"], 0) + item["quantity"]
    assert sold == {p["product_id"]: p["quantity"] for p in report["purchased_by_product"]}
    by_id = {o["id"]: o for o in orders}
    redeemed = [c for c in report["coupons"]["items"] if c["redeemed_order_id"]]
    assert len(redeemed) == report["coupons"]["redeemed"] == 2
    for coupon in redeemed:
        order = by_id[coupon["redeemed_order_id"]]
        assert (order["coupon_code"], order["user_id"]) == (
            coupon["code"], coupon["redeemed_user_id"])
    assert [o["created_at"] for o in orders] == sorted(o["created_at"] for o in orders)


@pytest.mark.parametrize("query", ["limit=0", "limit=501", "limit=x", "offset=-1", "limit=1.5"])
def test_order_list_rejects_bad_paging(store, query):
    status, body = store.call("GET", f"/admin/orders?{query}")
    assert (status, body["error"]["code"]) == (400, "validation_error")
