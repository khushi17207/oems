"""Test fixtures.

The suite runs against a REAL MySQL server, in a dedicated database (oems_test) that
the suite creates and drops itself. It never touches the development database.
MySQL behaviour (triggers, views, stored programs, constraints) is not emulated.

Requirements: the administrator credentials in .env (MYSQL_ADMIN_USER /
MYSQL_ADMIN_PASSWORD). If MySQL is unreachable the whole suite is SKIPPED with
the reason — never reported as passed.
"""

from __future__ import annotations

import os
import tempfile

# --- must happen before any app module reads the settings ---------------------
os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "oems_test")
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["LOG_LEVEL"] = "WARNING"
# the dashboard rewrites students.sql / faculty.sql after each change: never touch the project's files
os.environ["SQL_FILES_DIR"] = tempfile.mkdtemp(prefix="oems-sql-files-")

import pymysql  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db import initializer as init  # noqa: E402

PASSWORD = "Password@123"


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def test_database(settings):
    assert settings.db_name != "oems_db", "refusing to use the development database"
    try:
        admin = init.admin_connect(settings)
    except pymysql.MySQLError as exc:
        pytest.skip(f"MySQL not reachable with the administrator account: {exc.args[-1]}")
    try:
        init.check_server(admin)
        init.allow_routine_creation(admin)
        init.create_database(admin, settings.db_name, drop_first=True)
        init.create_app_account(admin, settings, [settings.db_name])
    finally:
        admin.close()
    init.migrate(settings, settings.db_name)
    init.seed_database(settings, settings.db_name)
    yield
    from app.db.engines import dispose_all

    dispose_all()
    admin = init.admin_connect(settings)
    try:
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{settings.db_name}`")
            cur.execute(f"REVOKE ALL PRIVILEGES ON `{settings.db_name}`.* FROM %s@%s",
                        (settings.db_app_user, settings.db_account_host))
    finally:
        admin.close()


@pytest.fixture(scope="session")
def client(test_database):
    from app.main import app

    with TestClient(app) as c:
        yield c


def _login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin_h(client):
    return _login(client, "admin")


@pytest.fixture()
def admin_db(settings):
    """Administrator connection to the test database (autocommit)."""
    conn = init.admin_connect(settings, settings.db_name)
    yield conn
    conn.close()


def app_connect(settings, autocommit: bool = True):
    """Connection as the API's own least-privilege account."""
    return init.connect(settings, settings.db_app_user, settings.db_app_password.get_secret_value(),
                        settings.db_name, autocommit)


def scalar(conn, sql, args=None):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchone()[0]


def year_id(conn, code: str) -> int:
    return scalar(conn, "SELECT year_id FROM academic_year WHERE year_code = %s", (code,))


def mysql_errno(excinfo) -> int:
    return excinfo.value.args[0]
