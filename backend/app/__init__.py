import atexit

from flask import Flask

from .cli import register_commands
from .config import Config
from .db import create_pool
from .errors import register_error_handlers
from .routes import admin, api


def create_app(config=None):
    """Build the Flask app: pool, blueprints, error handlers, CLI commands."""
    config = config or Config()
    app = Flask(__name__)
    app.config.update(STORE=config, MAX_CONTENT_LENGTH=16 * 1024)
    pool = create_pool(config)
    app.extensions["db_pool"] = pool
    atexit.register(pool.close)
    if not config.auth_enabled:
        app.logger.warning(
            "AUTH_ENABLED is false: every caller is an administrator. Do not expose this.")
    app.register_blueprint(api)
    app.register_blueprint(admin)
    register_error_handlers(app)
    register_commands(app, pool, config)
    return app
