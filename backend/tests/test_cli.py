"""The operator commands: database setup and demo tokens."""

import json

import flask
import jwt
import pytest

from app import dev_tokens
from app.cli import register_commands
from app.config import Config


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


@pytest.fixture
def secret(app):
    return app.config["STORE"].jwt_secret


def test_init_db_is_safe_to_repeat(runner, store):
    store.sql("UPDATE products SET inventory = 1")
    assert "Database ready." in runner.invoke(args=["init-db"]).output
    assert {row["inventory"] for row in store.sql("SELECT inventory FROM products")} == {1}


def test_dev_token_prints_a_token_with_the_users_role(runner, secret):
    result = runner.invoke(args=["dev-token", "5"])
    claims = jwt.decode(result.output.strip(), secret, algorithms=["HS256"])
    assert (claims["sub"], claims["role"]) == ("5", "admin")


def test_init_db_can_skip_the_seed_data(runner, store):
    store.sql("DELETE FROM users")
    runner.invoke(args=["init-db", "--no-seed"])
    assert store.sql("SELECT count(*) AS n FROM users")[0]["n"] == 0


def test_dev_token_rejects_an_unknown_user(runner):
    result = runner.invoke(args=["dev-token", "999"])
    assert result.exit_code != 0 and "No user with id 999" in result.output


def test_dev_tokens_writes_one_token_per_user(runner, secret, tmp_path, monkeypatch):
    target = tmp_path / "tokens.js"
    monkeypatch.setattr(dev_tokens, "TOKENS_FILE", target)
    assert "Wrote tokens for 5 users." in runner.invoke(args=["dev-tokens"]).output
    users = json.loads(target.read_text().split("USERS = ", 1)[1])
    assert [user["role"] for user in users] == ["customer"] * 4 + ["admin"]
    assert all(jwt.decode(u["token"], secret, algorithms=["HS256"]) for u in users)


@pytest.mark.parametrize("command", [["dev-token", "1"], ["dev-tokens"]])
def test_token_commands_need_a_secret(app, command):
    bare = flask.Flask("bare")
    register_commands(bare, app.extensions["db_pool"], Config(auth_enabled=False, jwt_secret=None))
    result = bare.test_cli_runner().invoke(args=command)
    assert result.exit_code != 0 and "JWT_SECRET" in result.output


def test_reset_db_asks_before_deleting_anything(runner, store):
    store.sql("UPDATE products SET inventory = 1")
    result = runner.invoke(args=["reset-db"], input="n\n")
    assert result.exit_code != 0
    assert {row["inventory"] for row in store.sql("SELECT inventory FROM products")} == {1}


def test_reset_db_removes_everything_and_seeds_again(runner, store):
    store.checkout(store.cart({1: 1}))
    store.sql("UPDATE users SET role = 'customer'")
    assert "Database reset." in runner.invoke(args=["reset-db", "--yes"]).output
    assert store.sql("SELECT count(*) AS n FROM orders")[0]["n"] == 0
    assert store.sql("SELECT count(*) AS n FROM users WHERE role = 'admin'")[0]["n"] == 1
    assert store.sql("SELECT count(*) AS n FROM coupons")[0]["n"] == 0
