"""Settings that would make the service unsafe or ambiguous are refused at start-up."""

import pytest

from app.config import Config

LONG_ENOUGH = "x" * 32


@pytest.mark.parametrize("secret", [None, "", "short", "x" * 31])
def test_authentication_cannot_be_enabled_without_a_proper_secret(secret):
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Config(auth_enabled=True, jwt_secret=secret)


def test_authentication_can_be_enabled_with_a_long_enough_secret():
    assert Config(auth_enabled=True, jwt_secret=LONG_ENOUGH).auth_enabled


def test_no_secret_is_needed_while_authentication_is_off():
    config = Config(auth_enabled=False, jwt_secret=None)
    assert (config.auth_enabled, config.jwt_secret) == (False, None)


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Config()

    monkeypatch.setenv("JWT_SECRET", LONG_ENOUGH)
    assert Config().auth_enabled

    monkeypatch.delenv("AUTH_ENABLED")
    assert not Config().auth_enabled  # the default is off


def test_there_is_no_built_in_secret(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    assert Config().jwt_secret is None


@pytest.mark.parametrize("name, value", [
    ("COUPON_PERCENT", "0"), ("COUPON_PERCENT", "101"), ("COUPON_EVERY_N_ORDERS", "0"),
    ("DB_POOL_MAX", "0"), ("DB_POOL_TIMEOUT", "0"),
    ("DB_LOCK_TIMEOUT_MS", "1"), ("DB_STATEMENT_TIMEOUT_MS", "0")])
def test_out_of_range_numbers_are_refused(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Config()


def test_the_pool_timeout_is_a_setting(monkeypatch):
    monkeypatch.setenv("DB_POOL_TIMEOUT", "3")
    assert Config().db_pool_timeout == 3
    monkeypatch.delenv("DB_POOL_TIMEOUT")
    assert Config().db_pool_timeout == 10


def test_the_pool_uses_the_configured_timeout(app):
    from app.db import create_pool

    pool = create_pool(Config(database_url=app.config["STORE"].database_url, db_pool_timeout=7))
    try:
        assert pool.timeout == 7
    finally:
        pool.close()
