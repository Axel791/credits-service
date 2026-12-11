"""Apply schema migrations, then grant only application DML to the runtime login."""

import asyncio
import sys
from pathlib import Path

from sqlalchemy import URL, make_url, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from credits_service.bootstrap.settings import Settings

MAX_ROLE_BYTES = 63
ROLE_SQL = """
DO $provision$
DECLARE
    login_name text := current_setting('credits.runtime_user');
    marker text := 'credits-service runtime role for ' || current_database();
    owned_role record;
BEGIN
    SELECT oid, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls
      INTO owned_role FROM pg_catalog.pg_roles WHERE rolname = login_name;
    IF FOUND THEN
        IF shobj_description(owned_role.oid, 'pg_authid') IS DISTINCT FROM marker
           OR owned_role.rolsuper OR owned_role.rolcreaterole OR owned_role.rolcreatedb
           OR owned_role.rolreplication OR owned_role.rolbypassrls
           OR EXISTS (SELECT FROM pg_catalog.pg_auth_members WHERE member = owned_role.oid) THEN
            RAISE EXCEPTION 'Refusing to modify an unrelated or privileged database role';
        END IF;
    ELSE
        EXECUTE format('CREATE ROLE %I LOGIN NOINHERIT', login_name);
        EXECUTE format('COMMENT ON ROLE %I IS %L', login_name, marker);
    END IF;
    EXECUTE format('ALTER ROLE %I PASSWORD %L',
                   login_name, current_setting('credits.runtime_password'));
    EXECUTE format('GRANT USAGE ON SCHEMA billing, generations TO %I', login_name);
    EXECUTE format(
        'GRANT SELECT, INSERT ON billing.accounts, billing.ledger_entries, '
        'generations.generations TO %I',
        login_name
    );
    EXECUTE format(
        'GRANT SELECT, INSERT, DELETE ON billing.refund_reservations TO %I', login_name
    );
    EXECUTE format('GRANT UPDATE (balance, updated_at) ON billing.accounts TO %I', login_name);
    EXECUTE format(
        'GRANT UPDATE (status, completed_at) ON generations.generations TO %I', login_name
    );
END;
$provision$
"""


def parse_roles(owner: URL, runtime: URL) -> tuple[str, str]:
    if (
        owner.drivername != "postgresql+asyncpg"
        or runtime.drivername != owner.drivername
        or not owner.username
        or not runtime.username
        or not runtime.password
        or runtime.username == owner.username
        or runtime.password == owner.password
        or len(runtime.username.encode()) > MAX_ROLE_BYTES
        or (owner.host, owner.port or 5432, owner.database)
        != (runtime.host, runtime.port or 5432, runtime.database)
        or not owner.database
        or {"user", "password", "host", "port", "database"}
        & (owner.query.keys() | runtime.query.keys())
    ):
        raise ValueError("Use distinct logins and passwords on the same database.")
    return runtime.username, str(runtime.password)


async def migrate(owner: URL, runtime: URL) -> None:
    username, password = parse_roles(owner, runtime)
    engine = create_async_engine(owner, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtext('credits-service-migrations'))")
            )
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "alembic", "upgrade", "head"
            )
            if await process.wait():
                raise SystemExit("Schema migration failed.")
            await connection.execute(
                text(
                    "SELECT set_config('credits.runtime_user', :username, true), "
                    "set_config('credits.runtime_password', :password, true)"
                ),
                {"username": username, "password": password},
            )
            await connection.execute(text(ROLE_SQL))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        owner_url = make_url(Settings().database_url.get_secret_value())
        app_url = make_url(Path("/run/secrets/RUNTIME_DATABASE_URL").read_text().strip())
        asyncio.run(migrate(owner_url, app_url))
    except (ArgumentError, ValueError, SQLAlchemyError, OSError):
        sys.exit("Role setup failed. Check secrets, owner access and runtime role ownership.")
