"""Coupons: discount arithmetic, single use and administrator generation."""

import pytest

from app.coupons import discount_for


@pytest.mark.parametrize("subtotal, percent, discount", [
    (999, 10, 100),   # 99.9 rounds up
    (994, 10, 99),    # 99.4 rounds down
    (5, 10, 1),       # exactly half rounds up
    (1, 100, 1),      # never more than the subtotal
    (0, 50, 0),
])
def test_discount_rounding(subtotal, percent, discount):
    assert discount_for(subtotal, percent) == discount


def milestone_coupons(store):
    return store.sql("SELECT milestone FROM coupons WHERE milestone IS NOT NULL ORDER BY milestone")


def test_orders_alone_never_create_a_coupon(store):
    store.place_orders(5, store.product("USB-C Cable")["id"])

    assert milestone_coupons(store) == []


def test_admin_generates_each_milestone_coupon_once_and_repeats_return_it(store):
    cable = store.product("USB-C Cable")["id"]
    store.place_orders(4, cable)
    status, body = store.call("POST", "/admin/coupons")
    assert (status, body["error"]["code"]) == (409, "no_eligible_milestone")
    assert body["error"]["details"] == {"orders_placed": 4, "next_milestone": 5}

    store.place_orders(1, cable)
    status, coupon = store.call("POST", "/admin/coupons")
    assert (status, coupon["milestone"], coupon["percent"]) == (201, 5, 10)

    status, again = store.call("POST", "/admin/coupons")
    assert (status, again["code"]) == (200, coupon["code"])
    assert "already generated for milestone 5" in again["message"]
    assert len(milestone_coupons(store)) == 1

    store.place_orders(5, cable)
    assert store.call("POST", "/admin/coupons")[1]["milestone"] == 10


def test_a_generated_coupon_can_be_used_by_anyone_but_only_once(store, mouse):
    store.place_orders(5, store.product("USB-C Cable")["id"])
    code = store.call("POST", "/admin/coupons")[1]["code"]

    status, order = store.checkout(store.cart({mouse["id"]: 1}, user_id=2), code)
    assert (status, order["discount_cents"]) == (201, 250)

    status, body = store.checkout(store.cart({mouse["id"]: 1}, user_id=3), code)
    assert (status, body["error"]["code"]) == (409, "coupon_already_redeemed")


def test_coupon_list_shows_only_unused_coupons(store, mouse):
    def codes():
        return [c["code"] for c in store.call("GET", "/coupons")[1]["coupons"]]

    assert codes() == ["FESTIVE25", "WELCOME10"]
    store.checkout(store.cart({mouse["id"]: 1}), "FESTIVE25")
    assert codes() == ["WELCOME10"]
