"""Accounts: sign-up and sign-in history.

Revision ID: 0003_accounts
Revises: 0002_dashboard
Create Date: 2026-10-25

  * adds student.last_login_at and faculty_admin.last_login_at
  * applies accounts.sql: table account_login, view sign_in_summary_view and
    trigger trg_account_login_after_insert (the file is idempotent)

On a database created after this release 0001 already applied everything, so the
column checks find nothing to do and re-applying accounts.sql changes nothing.
"""

from alembic import op
from app.core.config import DATABASE_DIR
from app.db.sql_script import load_script

revision = "0003_accounts"
down_revision = "0002_dashboard"
branch_labels = None
depends_on = None

LAST_LOGIN = {"student": "created_at", "faculty_admin": "created_at"}   # table -> column it follows


def _execute(sql: str, args=None) -> None:
    # the DBAPI cursor keeps '%' and ':' in SQL bodies from being read as parameters
    cursor = op.get_bind().connection.cursor()
    try:
        cursor.execute(sql, args)
    finally:
        cursor.close()


def _column_exists(table: str, column: str) -> bool:
    cursor = op.get_bind().connection.cursor()
    try:
        cursor.execute("SELECT COUNT(*) FROM information_schema.COLUMNS "
                       "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s", (table, column))
        return cursor.fetchone()[0] > 0
    finally:
        cursor.close()


def upgrade() -> None:
    for table, after in LAST_LOGIN.items():
        if not _column_exists(table, "last_login_at"):
            _execute(f"ALTER TABLE {table} ADD COLUMN last_login_at DATETIME NULL AFTER {after}")
    for statement in load_script(DATABASE_DIR / "accounts.sql"):
        _execute(statement.sql)


def downgrade() -> None:
    _execute("DROP TRIGGER IF EXISTS trg_account_login_after_insert")
    _execute("DROP VIEW IF EXISTS sign_in_summary_view")
    _execute("DROP TABLE IF EXISTS account_login")
    for table in LAST_LOGIN:
        if _column_exists(table, "last_login_at"):
            _execute(f"ALTER TABLE {table} DROP COLUMN last_login_at")
