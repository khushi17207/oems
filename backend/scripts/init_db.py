"""Initialise MySQL for OEMS.

    python scripts/init_db.py            # create or upgrade; seed an empty database
    python scripts/init_db.py --reset    # drop and rebuild the database (asks first)

Steps
  1. check the server version (8.0.16+) and allow trigger/function creation
  2. create the database <DB_NAME>
  3. create the least-privilege API account and grant its privileges
  4. migrate with Alembic (schema, indexes, views, routines, triggers; upgrades older databases)
  5. seed faculty.sql, students.sql and seed.sql (only when the database was empty)
  6. verify that the API account can connect

Uses the administrator credentials (MYSQL_ADMIN_USER / MYSQL_ADMIN_PASSWORD)
from .env. They are needed only here, never by the running API.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymysql  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db import initializer as init  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialise the OEMS MySQL database.")
    parser.add_argument("--reset", action="store_true", help="drop and recreate the database")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation with --reset")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    s = get_settings()

    if args.reset and not args.yes:
        answer = input(f"This DROPS `{s.db_name}` and all its data. Type 'yes': ")
        if answer.strip().lower() != "yes":
            print("Aborted.")
            return 1

    try:
        admin = init.admin_connect(s)
    except pymysql.MySQLError as exc:
        print(f"[x] Cannot connect as administrator '{s.mysql_admin_user}' at {s.db_host}:{s.db_port}: "
              f"{exc.args[-1]}\n    Check MYSQL_ADMIN_USER / MYSQL_ADMIN_PASSWORD / DB_HOST in .env "
              "and that the MySQL service is running.")
        return 2

    try:
        version = init.check_server(admin)
        print(f"[1/6] MySQL {version}")
        init.allow_routine_creation(admin)

        had_data = init.database_has_tables(admin, s.db_name) and not args.reset
        init.create_database(admin, s.db_name, drop_first=args.reset)
        print(f"[2/6] database `{s.db_name}` ready")

        init.create_app_account(admin, s, [s.db_name])
        print(f"[3/6] account {s.db_app_user}@'{s.db_account_host}' granted SELECT, INSERT, UPDATE, DELETE, "
              "EXECUTE, CREATE TEMPORARY TABLES")
    finally:
        admin.close()

    init.migrate(s, s.db_name)
    print("[4/6] Alembic migrations applied (alembic upgrade head)")

    if had_data:
        print("[5/6] database already had data — kept it (use --reset to rebuild)")
    else:
        init.seed_database(s, s.db_name)
        print("[5/6] seeded faculty.sql, students.sql and seed.sql")

    status = init.verify_app_account(s)
    if status != "ok":
        print(f"[x] {s.db_app_user} cannot connect: {status}\n"
              "    If the error says 'Access denied' for a TCP connection, set DB_ACCOUNT_HOST=% in .env "
              "and run this script again.")
        return 3
    print("[6/6] the API account connects successfully — OEMS database is ready.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except init.ScriptError as exc:
        print(f"[x] SQL error: {exc}")
        sys.exit(4)
