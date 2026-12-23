"""Dashboard release: academic years, student audit, new triggers, views and procedure.

Revision ID: 0002_dashboard
Revises: 0001_initial_schema
Create Date: 2026-10-24

The SQL files in /database describe the current schema, and 0001 applies them,
so a NEW database already has everything after 0001. This migration upgrades a
database created by the first release (0001 at that time):

  * creates academic_year (+ its four rows) and student_audit
  * adds student.year_id, fills it (student_id % 3 -> SE / TE / BE), then makes it
    NOT NULL with a foreign key
  * drops sql_execution_log (the SQL lab that used it was removed)
  * re-applies views.sql, procedures.sql and triggers.sql (all idempotent)

Each step checks the current state first, so running it on a new database is a no-op.
The downgrade removes the new objects and recreates sql_execution_log as it was.
"""

from alembic import op
from app.core.config import DATABASE_DIR
from app.db.sql_script import load_script

revision = "0002_dashboard"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

REAPPLY = ["views.sql", "procedures.sql", "triggers.sql", "seed_procedures.sql"]

# The first release's SQL-lab log table, kept here only so the downgrade can restore it.
V1_SQL_LOG = [
    """CREATE TABLE IF NOT EXISTS sql_execution_log (
        log_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        request_id     VARCHAR(64)     NOT NULL,
        user_role      VARCHAR(20)     NOT NULL,
        user_id        INT UNSIGNED    NULL,
        example_id     VARCHAR(80)     NULL,
        category       VARCHAR(40)     NOT NULL,
        execution_mode ENUM('EXAMPLE','CLEANUP','FREEFORM','EXPLAIN','PROCEDURE','REPORT','RESET') NOT NULL,
        target_db      VARCHAR(64)     NOT NULL,
        statement_text TEXT            NOT NULL,
        status         ENUM('SUCCESS','ERROR','REJECTED') NOT NULL,
        rows_returned  INT UNSIGNED    NOT NULL DEFAULT 0,
        rows_affected  BIGINT          NOT NULL DEFAULT 0,
        duration_ms    DECIMAL(10,3)   NOT NULL DEFAULT 0,
        error_code     INT             NULL,
        error_message  VARCHAR(500)    NULL,
        executed_at    DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
        CONSTRAINT pk_sql_execution_log PRIMARY KEY (log_id),
        CONSTRAINT chk_sql_log_duration CHECK (duration_ms >= 0)
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci""",
    "CREATE INDEX idx_sql_log_executed_at ON sql_execution_log (executed_at)",
    "CREATE INDEX idx_sql_log_status_time ON sql_execution_log (status, executed_at)",
]


def _cursor():
    return op.get_bind().connection.cursor()


def _execute(sql: str, args=None) -> None:
    cursor = _cursor()
    try:
        cursor.execute(sql, args)
    finally:
        cursor.close()


def _scalar(sql: str, args=None):
    cursor = _cursor()
    try:
        cursor.execute(sql, args)
        return cursor.fetchone()[0]
    finally:
        cursor.close()


def _statement(file: str, prefix: str) -> str:
    """The statement in database/<file> that starts with `prefix` (single source of truth)."""
    for statement in load_script(DATABASE_DIR / file):
        if statement.sql.startswith(prefix):
            return statement.sql
    raise LookupError(f"{prefix!r} not found in {file}")


def _table_exists(name: str) -> bool:
    return bool(_scalar("SELECT COUNT(*) FROM information_schema.TABLES "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s", (name,)))


def _index_exists(table: str, index: str) -> bool:
    return bool(_scalar("SELECT COUNT(*) FROM information_schema.STATISTICS "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND INDEX_NAME = %s", (table, index)))


def upgrade() -> None:
    if not _table_exists("academic_year"):
        _execute(_statement("schema.sql", "CREATE TABLE academic_year"))
        _execute(_statement("schema.sql", "INSERT INTO academic_year"))

    if not _table_exists("student_audit"):
        _execute(_statement("schema.sql", "CREATE TABLE student_audit"))

    has_year = _scalar("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                       "AND TABLE_NAME = 'student' AND COLUMN_NAME = 'year_id'")
    if not has_year:
        _execute("ALTER TABLE student ADD COLUMN year_id INT UNSIGNED NULL AFTER student_name")
        _execute("UPDATE student s JOIN academic_year y "
                 "ON y.year_code = ELT(1 + s.student_id % 3, 'SE', 'TE', 'BE') SET s.year_id = y.year_id")
        _execute("ALTER TABLE student MODIFY year_id INT UNSIGNED NOT NULL, "
                 "ADD CONSTRAINT fk_student_year FOREIGN KEY (year_id) "
                 "REFERENCES academic_year (year_id) ON UPDATE NO ACTION ON DELETE RESTRICT")

    for table, index in (("student_audit", "idx_student_audit_student_time"),
                         ("student_audit", "idx_student_audit_time"),
                         ("exam_audit", "idx_exam_audit_time")):
        if not _index_exists(table, index):
            _execute(_statement("indexes.sql", f"CREATE INDEX {index}"))

    _execute("DROP TABLE IF EXISTS sql_execution_log")

    for name in REAPPLY:
        for statement in load_script(DATABASE_DIR / name):
            _execute(statement.sql)


def downgrade() -> None:
    for trigger in ("trg_exam_before_update", "trg_student_before_insert", "trg_student_before_update",
                    "trg_student_after_insert", "trg_student_after_update", "trg_student_after_delete",
                    "trg_result_before_insert", "trg_result_before_update"):
        _execute(f"DROP TRIGGER IF EXISTS {trigger}")
    for view in ("student_year_view", "year_summary_view", "faculty_workload_view"):
        _execute(f"DROP VIEW IF EXISTS {view}")
    _execute("DROP PROCEDURE IF EXISTS sp_promote_students")
    if _index_exists("exam_audit", "idx_exam_audit_time"):
        _execute("DROP INDEX idx_exam_audit_time ON exam_audit")
    _execute("ALTER TABLE student DROP FOREIGN KEY fk_student_year")
    _execute("ALTER TABLE student DROP COLUMN year_id")
    _execute("DROP TABLE IF EXISTS student_audit")
    _execute("DROP TABLE IF EXISTS academic_year")
    if not _table_exists("sql_execution_log"):
        for statement in V1_SQL_LOG:
            _execute(statement)
