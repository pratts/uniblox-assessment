"""Settings, read from environment variables once at start-up."""

import os
from dataclasses import dataclass, field

MIN_SECRET_LENGTH = 32  # characters; HS256 expects a key at least as long as its 256-bit hash


def _env_flag(name, default):
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _env_int(name, default, minimum, maximum):
    value = int(os.environ.get(name, default))
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


@dataclass(frozen=True)
class Config:
    """Every setting. The defaults suit local development, not deployment."""
    database_url: str = field(default_factory=lambda: os.environ.get(
        "DATABASE_URL", "postgresql://store:store@127.0.0.1:5433/store"))
    coupon_every_n_orders: int = field(default_factory=lambda: _env_int(
        "COUPON_EVERY_N_ORDERS", 5, 1, 1_000_000))
    coupon_percent: int = field(default_factory=lambda: _env_int("COUPON_PERCENT", 10, 1, 100))
    # Off by default so that the API can be exercised without tokens. See auth.authenticate.
    auth_enabled: bool = field(default_factory=lambda: _env_flag("AUTH_ENABLED", "false"))
    # No default: a built-in secret would let anyone forge tokens. Required when auth is on.
    jwt_secret: str | None = field(default_factory=lambda: os.environ.get("JWT_SECRET") or None)
    db_pool_max: int = field(default_factory=lambda: _env_int("DB_POOL_MAX", 10, 1, 200))
    # Seconds a request waits for a free connection before answering 503 service_busy.
    db_pool_timeout: int = field(default_factory=lambda: _env_int("DB_POOL_TIMEOUT", 10, 1, 120))
    # Milliseconds a statement may wait for a row lock, or run in total, before the database
    # cancels it. A cancelled request rolls back and answers 503, so it is safe to retry.
    db_lock_timeout_ms: int = field(default_factory=lambda: _env_int(
        "DB_LOCK_TIMEOUT_MS", 5_000, 50, 600_000))
    db_statement_timeout_ms: int = field(default_factory=lambda: _env_int(
        "DB_STATEMENT_TIMEOUT_MS", 15_000, 50, 600_000))

    def __post_init__(self):
        if self.auth_enabled and len(self.jwt_secret or "") < MIN_SECRET_LENGTH:
            raise ValueError(
                f"AUTH_ENABLED=true needs JWT_SECRET to be set, at least {MIN_SECRET_LENGTH} "
                "characters long.")
