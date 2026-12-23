"""Deletes that work: rows that belong to a deleted row are deleted with it.

Revision ID: 0004_cascade_deletes
Revises: 0003_accounts
Create Date: 2026-10-25

Deleting a student, an exam or an attempt used to fail with MySQL error 1451 as
soon as anything referred to it. These foreign keys now use ON DELETE CASCADE:

  attempt.student_id, attempt.exam_id, exam_question.exam_id,
  answer.attempt_id, answer (attempt_id, exam_id), answer (exam_id, question_id),
  result.attempt_id

Faculty who own exams or questions, questions used in an exam and academic years
that still have students stay protected. The synthetic-student generator
sp_generate_bulk_data is dropped: students now come from database/students.sql.
Existing rows are not changed.
"""

from alembic import op

revision = "0004_cascade_deletes"
down_revision = "0003_accounts"
branch_labels = None
depends_on = None

# name -> (table, columns, referenced table, referenced columns)
FOREIGN_KEYS = {
    "fk_attempt_student": ("attempt", "student_id", "student", "student_id"),
    "fk_attempt_exam": ("attempt", "exam_id", "exam", "exam_id"),
    "fk_exam_question_exam": ("exam_question", "exam_id", "exam", "exam_id"),
    "fk_answer_attempt": ("answer", "attempt_id", "attempt", "attempt_id"),
    "fk_answer_attempt_exam": ("answer", "attempt_id, exam_id", "attempt", "attempt_id, exam_id"),
    "fk_answer_exam_question": ("answer", "exam_id, question_id", "exam_question", "exam_id, question_id"),
    "fk_result_attempt": ("result", "attempt_id", "attempt", "attempt_id"),
}


def _execute(sql: str, args=None) -> None:
    cursor = op.get_bind().connection.cursor()
    try:
        cursor.execute(sql, args)
    finally:
        cursor.close()


def _delete_rule(name: str) -> str | None:
    cursor = op.get_bind().connection.cursor()
    try:
        cursor.execute("SELECT DELETE_RULE FROM information_schema.REFERENTIAL_CONSTRAINTS "
                       "WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = %s", (name,))
        row = cursor.fetchone()
        return row[0] if row else None
    finally:
        cursor.close()


def _set_rule(rule: str) -> None:
    for name, (table, cols, ref, ref_cols) in FOREIGN_KEYS.items():
        if _delete_rule(name) == rule:
            continue
        _execute(f"ALTER TABLE {table} DROP FOREIGN KEY {name}")   # the same name cannot be re-added in one ALTER
        _execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY ({cols}) "
                 f"REFERENCES {ref} ({ref_cols}) ON UPDATE NO ACTION ON DELETE {rule}")


def upgrade() -> None:
    _set_rule("CASCADE")
    _execute("DROP PROCEDURE IF EXISTS sp_generate_bulk_data")


def downgrade() -> None:
    _set_rule("NO ACTION")
