"""`flask` commands for operating the demo: database setup and demo tokens."""

import click

from .db import drop_all, init_db
from .dev_tokens import token_for_user, write_tokens_file


def register_commands(app, pool, config):
    """Attach the operator commands to the app."""
    def require_secret():
        if not config.jwt_secret:
            raise click.ClickException("Set JWT_SECRET (the Makefile supplies a demo value).")

    @app.cli.command("init-db")
    @click.option("--no-seed", is_flag=True)
    def init_db_command(no_seed):
        """Create missing tables; load seed data only into an empty database."""
        init_db(pool, seed=not no_seed)
        click.echo("Database ready.")

    @app.cli.command("reset-db")
    @click.confirmation_option(prompt="This deletes ALL store data. Continue?")
    def reset_db_command():
        """Delete all store data, then recreate the tables and the seed data."""
        drop_all(pool)
        init_db(pool)
        click.echo("Database reset.")

    @app.cli.command("dev-tokens")
    def dev_tokens_command():
        """Write frontend/src/tokens.js with one demo token per seeded user."""
        require_secret()
        with pool.connection() as conn:
            count = write_tokens_file(conn, config.jwt_secret)
        click.echo(f"Wrote tokens for {count} users.")

    @app.cli.command("dev-token")
    @click.argument("user_id", type=int)
    def dev_token_command(user_id):
        """Print a demo token for one user, for use with curl."""
        require_secret()
        with pool.connection() as conn:
            token = token_for_user(conn, config.jwt_secret, user_id)
        if not token:
            raise click.ClickException(f"No user with id {user_id}.")
        click.echo(token)
