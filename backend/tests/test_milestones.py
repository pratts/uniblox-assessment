"""Coupon generation picks the smallest reached milestone that has no coupon yet."""

from app import coupons
from app.db import transaction

from .conftest import CONCURRENCY, run_together


def generate(app, every_n):
    with app.app_context(), transaction() as conn:
        coupon, created = coupons.generate(conn, every_n, 10)
    return coupon["milestone"], created


def test_changing_n_never_skips_a_reached_milestone(app, store):
    store.place_orders(10, store.product("USB-C Cable")["id"])
    assert store.call("POST", "/admin/coupons")[1]["milestone"] == 5    # n = 5 (the default)
    assert store.call("POST", "/admin/coupons")[1]["milestone"] == 10

    # n is lowered to 3: milestones 3, 6 and 9 were reached and never rewarded.
    assert [generate(app, 3) for _ in range(3)] == [(3, True), (6, True), (9, True)]
    assert generate(app, 3) == (10, False)  # nothing left: the latest coupon comes back


def test_a_later_milestone_is_not_issued_before_an_earlier_one(app, store):
    store.place_orders(12, store.product("USB-C Cable")["id"])
    assert [generate(app, 4) for _ in range(3)] == [(4, True), (8, True), (12, True)]


def test_concurrent_generation_issues_one_coupon_per_milestone(store):
    store.place_orders(10, store.product("USB-C Cable")["id"])

    results = run_together(*[lambda: store.call("POST", "/admin/coupons")] * CONCURRENCY)

    created = [body for status, body in results if status == 201]
    repeated = [body for status, body in results if status == 200]
    assert sorted(body["milestone"] for body in created) == [5, 10]
    assert len(repeated) == CONCURRENCY - 2
    assert {body["milestone"] for body in repeated} == {10}
    milestones = store.sql("SELECT milestone FROM coupons WHERE milestone IS NOT NULL")
    assert len(milestones) == 2
