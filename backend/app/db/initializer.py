"""Database bootstrap: server settings, database, MySQL account, schema and seed data.

Used by scripts/init_db.py and the test suite. The administrator account is
only ever used here — never by request handlers.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pymysql

from app.core.config import DATABASE_DIR, PROJECT_ROOT, Settings
from app.db.sql_script import load_script

log = logging.getLogger("oems.init")

# data files, in load order: staff and students (editable, kept in step by the dashboard), then the rest
SEED_FILES = ("faculty.sql", "students.sql", "seed.sql")
MIN_MYSQL = (8, 0, 16)


class ScriptError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# connections and script execution
# ---------------------------------------------------------------------------
def connect(settings: Settings, user: str, password: str, database: str | None = None,
            autocommit: bool = True) -> pymysql.Connection:
    return pymysql.connect(host=settings.db_host, port=settings.db_port, user=user, password=password,
                           database=database, charset="utf8mb4", autocommit=autocommit,
                           connect_timeout=10, read_timeout=600)


def admin_connect(settings: Settings, database: str | None = None) -> pymysql.Connection:
    return connect(settings, settings.mysql_admin_user, settings.mysql_admin_password.get_secret_value(), database)


def run_script(conn: pymysql.Connection, path: Path) -> int:
    """Execute every statement in a .sql file (DELIMITER-aware). Returns the statement count."""
    statements = load_script(path)
    with conn.cursor() as cur:
        for stmt in statements:
            try:
                cur.execute(stmt.sql)
                while cur.nextset():  # drain result sets produced by CALL
                    pass
            except pymysql.MySQLError as exc:
                raise ScriptError(f"{path.name} line {stmt.line}: {exc.args[-1]}") from exc
    return len(statements)


def seed(conn: pymysql.Connection) -> None:
    for name in SEED_FILES:
        run_script(conn, DATABASE_DIR / name)


def _quote_ident(name: str) -> str:
    if not name.replace("_", "").isalnum():
        raise ValueError(f"unsafe identifier: {name!r}")
    return f"`{name}`"


# ---------------------------------------------------------------------------
# server, database and account (administrator)
# ---------------------------------------------------------------------------
def check_server(conn: pymysql.Connection) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT VERSION()")
        version = cur.fetchone()[0]
    numbers = tuple(int("".join(ch for ch in part if ch.isdigit()) or 0)
                    for part in version.split("-")[0].split(".")[:3])
    if numbers < MIN_MYSQL:
        raise ScriptError(f"MySQL {version} found; OEMS needs 8.0.16 or later (CHECK constraints).")
    return version


def allow_routine_creation(conn: pymysql.Connection) -> None:
    """With binary logging on, creating functions/triggers needs
    log_bin_trust_function_creators = 1 unless the account has SUPER."""
    with conn.cursor() as cur:
        cur.execute("SELECT @@log_bin, @@log_bin_trust_function_creators")
        log_bin, trusted = cur.fetchone()
        if not log_bin or trusted:
            return
        try:
            cur.execute("SET PERSIST log_bin_trust_function_creators = 1")
        except pymysql.MySQLError:
            cur.execute("SET GLOBAL log_bin_trust_function_creators = 1")
        log.info("enabled log_bin_trust_function_creators")


def create_database(conn: pymysql.Connection, name: str, drop_first: bool = False) -> None:
    with conn.cursor() as cur:
        if drop_first:
            cur.execute(f"DROP DATABASE IF EXISTS {_quote_ident(name)}")
        cur.execute(f"CREATE DATABASE IF NOT EXISTS {_quote_ident(name)} "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")


def database_has_tables(conn: pymysql.Connection, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s", (name,))
        return cur.fetchone()[0] > 0


def create_app_account(conn: pymysql.Connection, settings: Settings, databases: list[str]) -> None:
    host = settings.db_account_host
    user, password = settings.db_app_user, settings.db_app_password.get_secret_value()
    with conn.cursor() as cur:
        cur.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (user, host, password))
        cur.execute("ALTER USER %s@%s IDENTIFIED BY %s", (user, host, password))  # keep in sync with .env
        # Privileges left by an older release (global SHOW_ROUTINE, TRIGGER / SHOW VIEW on the schema)
        # are removed, so the account ends up with exactly the grants below. Other schemas are untouched.
        grantee = f"'{user}'@'{host}'"
        cur.execute("SELECT PRIVILEGE_TYPE FROM information_schema.USER_PRIVILEGES "
                    "WHERE GRANTEE = %s AND PRIVILEGE_TYPE <> 'USAGE'", (grantee,))
        global_privileges = [row[0] for row in cur.fetchall()]
        if global_privileges:  # names come from MySQL itself
            cur.execute(f"REVOKE {', '.join(global_privileges)} ON *.* FROM %s@%s", (user, host))
        for db in databases:
            cur.execute("SELECT COUNT(*) FROM information_schema.SCHEMA_PRIVILEGES "
                        "WHERE GRANTEE = %s AND TABLE_SCHEMA = %s", (grantee, db))
            if cur.fetchone()[0]:
                cur.execute(f"REVOKE ALL PRIVILEGES ON {_quote_ident(db)}.* FROM %s@%s", (user, host))
            cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE, EXECUTE, CREATE TEMPORARY TABLES "
                        f"ON {_quote_ident(db)}.* TO %s@%s",
                        (user, host))


# ---------------------------------------------------------------------------
# migrations and seed
# ---------------------------------------------------------------------------
def migrate(settings: Settings, database: str) -> None:
    from alembic.config import Config

    from alembic import command
    from app.db.engines import mysql_url

    cfg = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "alembic"))
    cfg.attributes["url"] = mysql_url(settings.mysql_admin_user,
                                      settings.mysql_admin_password.get_secret_value(), database, settings)
    command.upgrade(cfg, "head")


def seed_database(settings: Settings, database: str) -> None:
    conn = admin_connect(settings, database)
    try:
        seed(conn)
    finally:
        conn.close()


def verify_app_account(settings: Settings) -> str:
    """'ok' when the API account can connect, otherwise the MySQL error."""
    try:
        connect(settings, settings.db_app_user, settings.db_app_password.get_secret_value(),
                settings.db_name).close()
        return "ok"
    except pymysql.MySQLError as exc:
        return str(exc.args[-1])
