"""Database-level tests: constraints, views, triggers, routines, transactions, privileges, plans.

These run directly against MySQL (no API) to prove the rules live in the database.
"""

import json

import pymysql
import pytest

from tests.conftest import app_connect, mysql_errno, scalar, year_id


# --------------------------------------------------------------------------- constraints
def test_duplicate_email_rejected(admin_db):
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO student (student_name, year_id, email, username, password_hash) "
                    "VALUES ('Dup', %s, 'aarav.shah@students.oems.edu', 'dup_user_1', 'x')", (year_id(admin_db, "SE"),))
    assert mysql_errno(exc) == 1062 and "uq_student_email" in exc.value.args[1]


def test_foreign_key_violations(admin_db):
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO attempt (student_id, exam_id) VALUES (99999999, 1)")
    assert mysql_errno(exc) == 1452
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:   # question used in an exam
        cur.execute("DELETE FROM question WHERE question_id = 1")
    assert mysql_errno(exc) == 1451
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:   # faculty who owns exams
        cur.execute("DELETE FROM faculty_admin WHERE faculty_admin_id = 2")
    assert mysql_errno(exc) == 1451


def test_deleting_an_exam_or_student_cascades(admin_db):
    admin_db.begin()
    try:
        with admin_db.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM answer an JOIN attempt a USING (attempt_id) WHERE a.exam_id = 1")
            assert cur.fetchone()[0] > 0
            cur.execute("DELETE FROM exam WHERE exam_id = 1")
            for table in ("exam_question", "attempt", "answer"):
                cur.execute(f"SELECT COUNT(*) FROM {table} WHERE exam_id = 1")
                assert cur.fetchone() == (0,), table
            cur.execute("SELECT MIN(student_id) FROM attempt")
            sid = cur.fetchone()[0]
            cur.execute("DELETE FROM student WHERE student_id = %s", (sid,))
            cur.execute("SELECT COUNT(*) FROM attempt WHERE student_id = %s", (sid,))
            assert cur.fetchone() == (0,)
            cur.execute("SELECT COUNT(*) FROM result r LEFT JOIN attempt a USING (attempt_id) "
                        "WHERE a.attempt_id IS NULL")
            assert cur.fetchone() == (0,)                                           # no orphan results
    finally:
        admin_db.rollback()


def test_students_come_from_students_sql(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("SELECT y.year_code, COUNT(s.student_id) FROM academic_year y "
                    "LEFT JOIN student s ON s.year_id = y.year_id GROUP BY y.year_code")
        counts = dict(cur.fetchall())
        cur.execute("SELECT COUNT(*) FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE() "
                    "AND ROUTINE_NAME = 'sp_generate_bulk_data'")
        assert cur.fetchone() == (0,)                                              # no generated students
    assert set(counts) == {"FE", "SE", "TE", "BE"} and all(5 <= n <= 10 for n in counts.values()), counts


def test_answer_must_belong_to_attempt_exam(admin_db):
    """Composite FK: the answered question must be assigned to the attempt's exam."""
    attempt_id = scalar(admin_db, "SELECT attempt_id FROM attempt WHERE exam_id = 5 AND status = 'IN_PROGRESS' LIMIT 1")
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO answer (attempt_id, exam_id, question_id) VALUES (%s, 5, 1)", (attempt_id,))
    assert mysql_errno(exc) == 1452 and "fk_answer_exam_question" in exc.value.args[1]
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:  # lie about the exam
        cur.execute("INSERT INTO answer (attempt_id, exam_id, question_id) VALUES (%s, 1, 1)", (attempt_id,))
    assert mysql_errno(exc) == 1452


@pytest.mark.parametrize("sql", [
    "UPDATE exam SET duration_minutes = 0 WHERE exam_id = 7",
    "UPDATE exam SET duration_minutes = 601 WHERE exam_id = 7",
    "UPDATE exam SET duration_minutes = 500 WHERE exam_id = 9",          # longer than the 2 h window
    "UPDATE exam SET deadline = exam_date WHERE exam_id = 9",
    "UPDATE question SET marks = 0 WHERE question_id = 1",
    "UPDATE exam_question SET marks_assigned = -1 WHERE exam_id = 1 AND question_id = 1",
    "INSERT INTO question (created_by, question_text, question_type, options, marks, correct_answer) "
    "VALUES (2, 'q', 'MCQ', JSON_ARRAY('one'), 1, 'one')",
    "INSERT INTO question (created_by, question_text, question_type, marks, correct_answer) "
    "VALUES (2, 'q', 'TRUE_FALSE', 1, 'MAYBE')",
    "INSERT INTO student (student_name, year_id, email, username, password_hash) "
    "SELECT 'X', MIN(year_id), 'not-an-email', 'abc_x', 'h' FROM academic_year",
    "UPDATE academic_year SET year_code = 'se' WHERE year_code = 'SE'",
    "UPDATE academic_year SET sort_order = 0 WHERE year_code = 'SE'",
])
def test_check_constraints(admin_db, sql):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute(sql)
    assert mysql_errno(exc) == 3819


def test_not_null_and_defaults(admin_db):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO exam (created_by, title, subject, exam_date, deadline, duration_minutes) "
                    "VALUES (2, NULL, 'S', NOW(), NOW() + INTERVAL 1 DAY, 30)")
    assert mysql_errno(exc) == 1048
    admin_db.begin()
    with admin_db.cursor() as cur:
        cur.execute("INSERT INTO exam (created_by, title, subject, exam_date, deadline, duration_minutes) "
                    "VALUES (2, 'Defaults', 'S', NOW(), NOW() + INTERVAL 1 DAY, 30)")
        cur.execute("SELECT status, total_marks, pass_percentage, results_released FROM exam WHERE exam_id = %s",
                    (cur.lastrowid,))
        assert cur.fetchone() == ("SCHEDULED", 0, 40, 0)
    admin_db.rollback()


def test_duplicate_attempt_and_result_rejected(admin_db):
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO attempt (student_id, exam_id) VALUES (1, 1)")
    assert mysql_errno(exc) == 1062
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO result (attempt_id, marks_obtained, percentage, result_status) "
                    "SELECT attempt_id, 1, 1, 'FAIL' FROM result LIMIT 1")
    assert mysql_errno(exc) == 1062


# --------------------------------------------------------------------------- views
def test_views_match_base_tables(admin_db):
    assert scalar(admin_db, "SELECT COUNT(*) FROM student_result_view") == scalar(admin_db,
                                                                                  "SELECT COUNT(*) FROM result")
    with admin_db.cursor() as cur:
        cur.execute("""SELECT v.exam_id, v.evaluated_count, v.avg_percentage,
                              (SELECT COUNT(*) FROM result r JOIN attempt a ON a.attempt_id = r.attempt_id
                                WHERE a.exam_id = v.exam_id),
                              (SELECT ROUND(AVG(r.percentage), 2) FROM result r
                                 JOIN attempt a ON a.attempt_id = r.attempt_id WHERE a.exam_id = v.exam_id)
                         FROM exam_performance_view v""")
        for exam_id, evaluated, avg, expected_count, expected_avg in cur.fetchall():
            assert evaluated == expected_count and avg == expected_avg, exam_id
        cur.execute("SELECT exam_id, question_count FROM exam_overview")
        for exam_id, count in cur.fetchall():
            assert count == scalar(admin_db, "SELECT COUNT(*) FROM exam_question WHERE exam_id = %s", (exam_id,))


# --------------------------------------------------------------------------- triggers
def test_audit_trigger_records_old_and_new(admin_db):
    before = scalar(admin_db, "SELECT COUNT(*) FROM exam_audit WHERE exam_id = 7")
    old = scalar(admin_db, "SELECT duration_minutes FROM exam WHERE exam_id = 7")
    with admin_db.cursor() as cur:
        cur.execute("UPDATE exam SET duration_minutes = %s WHERE exam_id = 7", (old + 1,))
        cur.execute("SELECT action, changed_columns, old_duration, new_duration FROM exam_audit "
                    "WHERE exam_id = 7 ORDER BY audit_id DESC LIMIT 1")
        assert cur.fetchone() == ("UPDATE", "duration_minutes", old, old + 1)
        cur.execute("UPDATE exam SET duration_minutes = %s WHERE exam_id = 7", (old + 1,))   # no change
    assert scalar(admin_db, "SELECT COUNT(*) FROM exam_audit WHERE exam_id = 7") == before + 1
    with admin_db.cursor() as cur:
        cur.execute("UPDATE exam SET duration_minutes = %s WHERE exam_id = 7", (old,))


def test_trigger_write_rolls_back_with_transaction(settings):
    conn = app_connect(settings, autocommit=False)
    try:
        before = scalar(conn, "SELECT COUNT(*) FROM exam_audit")
        with conn.cursor() as cur:
            cur.execute("UPDATE exam SET duration_minutes = duration_minutes + 1 WHERE exam_id = 9")
        assert scalar(conn, "SELECT COUNT(*) FROM exam_audit") == before + 1
        conn.rollback()
        assert scalar(conn, "SELECT COUNT(*) FROM exam_audit") == before
    finally:
        conn.close()


def test_total_marks_maintained_by_triggers(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("""SELECT e.exam_id FROM exam e
                        WHERE e.total_marks <> (SELECT COALESCE(SUM(marks_assigned), 0)
                                                  FROM exam_question eq WHERE eq.exam_id = e.exam_id)""")
        assert cur.fetchall() == ()
        cur.execute("INSERT INTO exam_question VALUES (9, 56, 1, 2.5)")
        assert scalar(admin_db, "SELECT total_marks FROM exam WHERE exam_id = 9") == 2.5
        cur.execute("DELETE FROM exam_question WHERE exam_id = 9 AND question_id = 56")
        assert scalar(admin_db, "SELECT total_marks FROM exam WHERE exam_id = 9") == 0


def test_answer_trigger_rules(admin_db):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("UPDATE answer SET selected_answer = 'changed' WHERE attempt_id = 1 AND question_id = 1")
    assert mysql_errno(exc) == 1644
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("UPDATE answer SET marks_obtained = 99 WHERE attempt_id = 1 AND question_id = 1")
    assert mysql_errno(exc) == 1644


# --------------------------------------------------------------------------- routines
def test_get_exam_details_returns_two_result_sets(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("CALL GetExamDetails(1)")
        summary = cur.fetchall()
        assert cur.nextset()
        questions = cur.fetchall()
        while cur.nextset():
            pass
    assert summary[0][0] == 1 and len(questions) == 10


def test_routine_errors_and_function(admin_db):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("CALL GetExamDetails(424242)")
    assert mysql_errno(exc) == 1644 and "does not exist" in exc.value.args[1]
    assert float(scalar(admin_db, "SELECT fn_marks_percentage(13.5, 17)")) == pytest.approx(79.41)
    assert scalar(admin_db, "SELECT fn_marks_percentage(5, 0)") == 0
    assert scalar(admin_db, "SELECT fn_marks_percentage(20, 10)") == 100
    assert scalar(admin_db, "SELECT fn_marks_percentage(NULL, 10)") is None
    assert scalar(admin_db, "SELECT fn_result_status(39.99, 40)") == "FAIL"


def test_out_parameters(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("CALL sp_exam_attempt_stats(1, @t, @e, @a)")
        cur.execute("SELECT @t, @e")
        total, evaluated = cur.fetchone()
    assert total == scalar(admin_db, "SELECT COUNT(*) FROM attempt WHERE exam_id = 1") and evaluated <= total


def test_finalize_procedure_requires_grading(admin_db):
    attempt_id = scalar(admin_db, "SELECT MIN(attempt_id) FROM attempt WHERE status = 'SUBMITTED'")
    admin_db.begin()
    try:
        with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
            cur.execute("CALL sp_finalize_attempt(%s)", (attempt_id,))
        assert "not graded" in exc.value.args[1]
        with admin_db.cursor() as cur:
            cur.execute("UPDATE answer SET marks_obtained = 1 WHERE attempt_id = %s AND marks_obtained IS NULL",
                        (attempt_id,))
            cur.execute("CALL sp_finalize_attempt(%s)", (attempt_id,))
        assert scalar(admin_db, "SELECT status FROM attempt WHERE attempt_id = %s", (attempt_id,)) == "EVALUATED"
        assert scalar(admin_db, "SELECT COUNT(*) FROM result WHERE attempt_id = %s", (attempt_id,)) == 1
    finally:
        admin_db.rollback()
    assert scalar(admin_db, "SELECT status FROM attempt WHERE attempt_id = %s", (attempt_id,)) == "SUBMITTED"


# --------------------------------------------------------------------------- transactions
def test_commit_rollback_savepoint(settings):
    conn = app_connect(settings, autocommit=False)
    observer = app_connect(settings)
    try:
        original = scalar(conn, "SELECT title FROM exam WHERE exam_id = 9")
        with conn.cursor() as cur:
            cur.execute("UPDATE exam SET title = 'T1' WHERE exam_id = 9")
            cur.execute("SAVEPOINT s1")
            cur.execute("UPDATE exam SET title = 'T2' WHERE exam_id = 9")
            assert scalar(conn, "SELECT title FROM exam WHERE exam_id = 9") == "T2"
            assert scalar(observer, "SELECT title FROM exam WHERE exam_id = 9") == original  # isolation
            cur.execute("ROLLBACK TO SAVEPOINT s1")
            assert scalar(conn, "SELECT title FROM exam WHERE exam_id = 9") == "T1"
        conn.rollback()
        assert scalar(observer, "SELECT title FROM exam WHERE exam_id = 9") == original
        with conn.cursor() as cur:
            cur.execute("UPDATE exam SET title = 'Committed title' WHERE exam_id = 9")
        conn.commit()
        assert scalar(observer, "SELECT title FROM exam WHERE exam_id = 9") == "Committed title"
        with conn.cursor() as cur:
            cur.execute("UPDATE exam SET title = %s WHERE exam_id = 9", (original,))
        conn.commit()
    finally:
        conn.close()
        observer.close()


# --------------------------------------------------------------------------- privileges
def test_app_account_has_only_dml_and_execute(settings):
    conn = app_connect(settings)
    try:
        for sql in ("CREATE TABLE nope (id INT)", "DROP VIEW year_summary_view",
                    "DROP TRIGGER trg_student_before_insert"):
            with pytest.raises(pymysql.MySQLError) as exc, conn.cursor() as cur:
                cur.execute(sql)
            assert mysql_errno(exc) in (1142, 1227)
    finally:
        conn.close()


# --------------------------------------------------------------------------- indexes / plans
def test_email_lookup_uses_unique_index(settings):
    conn = app_connect(settings)
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("EXPLAIN SELECT * FROM student WHERE email = 'aarav.shah@students.oems.edu'")
            plan = cur.fetchone()
            assert plan["key"] == "uq_student_email" and plan["type"] == "const"
            cur.execute("EXPLAIN SELECT * FROM student WHERE LOWER(email) = 'aarav.shah@students.oems.edu'")
            assert cur.fetchone()["type"] == "ALL"
    finally:
        conn.close()


# --------------------------------------------------------------------------- academic years
def test_academic_years_seeded_in_order(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("SELECT year_code FROM academic_year ORDER BY sort_order")
        assert [r[0] for r in cur.fetchall()] == ["FE", "SE", "TE", "BE"]
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id IS NULL") == 0


def test_student_year_is_required_and_checked(admin_db):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO student (student_name, email, username, password_hash) "
                    "VALUES ('No Year', 'no.year@x.edu', 'no_year', 'h')")
    assert mysql_errno(exc) == 1364
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:
        cur.execute("UPDATE student SET year_id = 999 WHERE student_id = 1")
    assert mysql_errno(exc) == 1452
    with pytest.raises(pymysql.IntegrityError) as exc, admin_db.cursor() as cur:   # ON DELETE RESTRICT
        cur.execute("DELETE FROM academic_year WHERE year_code = 'SE'")
    assert mysql_errno(exc) == 1451


# --------------------------------------------------------------------------- student triggers
def _insert_student(cur, name, email, username, year):
    cur.execute("INSERT INTO student (student_name, year_id, email, username, password_hash) "
                "VALUES (%s, %s, %s, %s, 'hash')", (name, year, email, username))
    return cur.lastrowid


def test_student_triggers_clean_values_and_write_audit(admin_db):
    se, te = year_id(admin_db, "SE"), year_id(admin_db, "TE")
    admin_db.begin()
    try:
        with admin_db.cursor() as cur:
            sid = _insert_student(cur, "  Zoya Merchant  ", "  Zoya.Merchant@Example.COM ", "zoya.merchant", se)
            cur.execute("SELECT student_name, email FROM student WHERE student_id = %s", (sid,))
            assert cur.fetchone() == ("Zoya Merchant", "zoya.merchant@example.com")
            cur.execute("UPDATE student SET year_id = %s, password_hash = 'new' WHERE student_id = %s", (te, sid))
            cur.execute("UPDATE student SET year_id = %s WHERE student_id = %s", (te, sid))        # no change
            cur.execute("DELETE FROM student WHERE student_id = %s", (sid,))
            cur.execute("SELECT action, changed_columns, old_values, new_values FROM student_audit "
                        "WHERE student_id = %s ORDER BY audit_id", (sid,))
            rows = cur.fetchall()
        assert [r[0] for r in rows] == ["INSERT", "UPDATE", "DELETE"]
        assert json.loads(rows[0][3])["email"] == "zoya.merchant@example.com" and rows[0][2] is None
        assert rows[1][1] == "year_id,password"
        assert json.loads(rows[1][2])["year_id"] == se and json.loads(rows[1][3])["year_id"] == te
        assert "password" not in rows[1][3] and rows[2][3] is None
    finally:
        admin_db.rollback()


@pytest.mark.parametrize("name, message", [
    ("   ", "cannot be empty"),
    ("Agent 47", "cannot contain digits"),
])
def test_student_name_rules(admin_db, name, message):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        _insert_student(cur, name, "rule.check@x.edu", "rule_check", year_id(admin_db, "SE"))
    assert mysql_errno(exc) == 1644 and message in exc.value.args[1]
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("UPDATE student SET student_name = %s WHERE student_id = 1", (name,))
    assert mysql_errno(exc) == 1644 and message in exc.value.args[1]


# --------------------------------------------------------------------------- answer / exam / result triggers
def _open_slot(admin_db, question_type):
    """An IN_PROGRESS attempt plus an unanswered question of the given type on its exam."""
    with admin_db.cursor() as cur:
        cur.execute("""SELECT a.attempt_id, q.question_id, q.options, eq.marks_assigned
                         FROM attempt a JOIN exam_question eq ON eq.exam_id = a.exam_id
                         JOIN question q ON q.question_id = eq.question_id
                        WHERE a.status = 'IN_PROGRESS' AND q.question_type = %s
                          AND NOT EXISTS (SELECT 1 FROM answer x
                                           WHERE x.attempt_id = a.attempt_id AND x.question_id = q.question_id)
                        ORDER BY a.attempt_id, q.question_id LIMIT 1""", (question_type,))
        return cur.fetchone()


def _answer(cur, attempt_id, question_id, selected, marks=None):
    cur.execute("INSERT INTO answer (attempt_id, question_id, selected_answer, marks_obtained) "
                "VALUES (%s, %s, %s, %s)", (attempt_id, question_id, selected, marks))
    return cur.lastrowid


def test_mcq_answer_must_be_an_option(admin_db):
    attempt_id, question_id, options, _ = _open_slot(admin_db, "MCQ")
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        _answer(cur, attempt_id, question_id, "Not an option")
    assert mysql_errno(exc) == 1644 and "is not an option of question" in exc.value.args[1]
    admin_db.begin()
    try:
        with admin_db.cursor() as cur:
            answer_id = _answer(cur, attempt_id, question_id, json.loads(options)[0])
            cur.execute("SELECT exam_id = (SELECT exam_id FROM attempt WHERE attempt_id = %s) FROM answer "
                        "WHERE answer_id = %s", (attempt_id, answer_id))
            assert cur.fetchone() == (1,)                     # exam_id copied from the attempt
    finally:
        admin_db.rollback()


def test_true_false_answer_rules(admin_db):
    attempt_id, question_id, _, _ = _open_slot(admin_db, "TRUE_FALSE")
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        _answer(cur, attempt_id, question_id, "MAYBE")
    assert mysql_errno(exc) == 1644 and "only TRUE or FALSE" in exc.value.args[1]
    admin_db.begin()
    try:
        with admin_db.cursor() as cur:
            answer_id = _answer(cur, attempt_id, question_id, " true ")
        assert scalar(admin_db, "SELECT selected_answer FROM answer WHERE answer_id = %s", (answer_id,)) == "TRUE"
    finally:
        admin_db.rollback()


def test_answer_marks_rules(admin_db):
    attempt_id, question_id, options, max_marks = _open_slot(admin_db, "MCQ")
    option = json.loads(options)[0]
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        _answer(cur, attempt_id, question_id, option, -1)
    assert mysql_errno(exc) == 1644 and "cannot be negative" in exc.value.args[1]
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        _answer(cur, attempt_id, question_id, option, max_marks + 1)
    assert mysql_errno(exc) == 1644 and "worth at most" in exc.value.args[1]


def test_answers_locked_after_submission(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("""SELECT a.attempt_id, eq.question_id FROM attempt a
                         JOIN exam_question eq ON eq.exam_id = a.exam_id
                        WHERE a.status = 'EVALUATED' AND NOT EXISTS (
                              SELECT 1 FROM answer x
                               WHERE x.attempt_id = a.attempt_id AND x.question_id = eq.question_id)
                        LIMIT 1""")
        slot = cur.fetchone()
    if slot is None:
        attempt_id = scalar(admin_db, "SELECT MIN(attempt_id) FROM attempt WHERE status = 'EVALUATED'")
        with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
            cur.execute("UPDATE answer SET selected_answer = 'x' WHERE attempt_id = %s LIMIT 1", (attempt_id,))
        assert mysql_errno(exc) == 1644 and "locked" in exc.value.args[1]
        return
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        _answer(cur, slot[0], slot[1], None)
    assert mysql_errno(exc) == 1644 and "already EVALUATED" in exc.value.args[1]


def test_finished_exam_cannot_be_reopened(admin_db):
    exam_id = scalar(admin_db, "SELECT MIN(exam_id) FROM exam WHERE status IN ('COMPLETED', 'CANCELLED')")
    for status in ("SCHEDULED", "ACTIVE"):
        with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
            cur.execute("UPDATE exam SET status = %s WHERE exam_id = %s", (status, exam_id))
        assert mysql_errno(exc) == 1644


def test_result_trigger_recomputes_percentage_and_status(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("""SELECT r.result_id, e.total_marks, e.pass_percentage FROM result r
                         JOIN attempt a ON a.attempt_id = r.attempt_id JOIN exam e ON e.exam_id = a.exam_id
                        WHERE e.total_marks > 0 ORDER BY r.result_id LIMIT 1""")
        result_id, total, pass_pct = cur.fetchone()
    admin_db.begin()
    try:
        with admin_db.cursor() as cur:
            cur.execute("UPDATE result SET marks_obtained = %s, percentage = 1, result_status = 'FAIL' "
                        "WHERE result_id = %s", (total, result_id))
            cur.execute("SELECT percentage, result_status FROM result WHERE result_id = %s", (result_id,))
            assert cur.fetchone() == (100, "PASS")
            cur.execute("UPDATE result SET marks_obtained = 0 WHERE result_id = %s", (result_id,))
            cur.execute("SELECT percentage, result_status FROM result WHERE result_id = %s", (result_id,))
            assert cur.fetchone() == (0, "FAIL" if pass_pct > 0 else "PASS")
        with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
            cur.execute("UPDATE result SET marks_obtained = %s WHERE result_id = %s", (total + 1, result_id))
        assert mysql_errno(exc) == 1644
    finally:
        admin_db.rollback()


# --------------------------------------------------------------------------- new views
def test_student_year_view(admin_db):
    assert scalar(admin_db, "SELECT COUNT(*) FROM student_year_view") == scalar(admin_db,
                                                                                "SELECT COUNT(*) FROM student")
    with admin_db.cursor() as cur:
        cur.execute("""SELECT v.year_code, s.year_id = y.year_id, v.attempt_count,
                              (SELECT COUNT(*) FROM attempt a WHERE a.student_id = s.student_id)
                         FROM student_year_view v JOIN student s USING (student_id)
                         JOIN academic_year y ON y.year_code = v.year_code WHERE s.student_id <= 20""")
        for _, same_year, count, expected in cur.fetchall():
            assert same_year == 1 and count == expected


def test_year_summary_view(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("SELECT year_id, year_code, students FROM year_summary_view ORDER BY sort_order")
        rows = cur.fetchall()
    assert [r[1] for r in rows] == ["FE", "SE", "TE", "BE"]
    for yid, _, students in rows:
        assert students == scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (yid,))
    assert sum(r[2] for r in rows) == scalar(admin_db, "SELECT COUNT(*) FROM student")


def test_faculty_workload_view(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("SELECT faculty_admin_id, exams_created, questions_authored FROM faculty_workload_view")
        for fid, exams, questions in cur.fetchall():
            assert exams == scalar(admin_db, "SELECT COUNT(*) FROM exam WHERE created_by = %s", (fid,))
            assert questions == scalar(admin_db, "SELECT COUNT(*) FROM question WHERE created_by = %s", (fid,))


# --------------------------------------------------------------------------- sp_promote_students
def test_promote_procedure_moves_a_whole_year(admin_db):
    fe, be = year_id(admin_db, "FE"), year_id(admin_db, "BE")
    with admin_db.cursor() as cur:
        cur.execute("SELECT student_id FROM student WHERE year_id = %s", (be,))
        moved = [r[0] for r in cur.fetchall()]
    in_fe = scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (fe,))
    with admin_db.cursor() as cur:
        cur.execute("CALL sp_promote_students('BE', 'FE', @moved)")
        cur.execute("SELECT @moved")
        assert cur.fetchone() == (len(moved),)
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (fe,)) == len(moved) + in_fe
    with admin_db.cursor() as cur:                      # move exactly those students back
        cur.execute(f"UPDATE student SET year_id = %s WHERE student_id IN ({','.join(map(str, moved))})", (be,))


@pytest.mark.parametrize("args, message", [
    ("'XX', 'SE'", "unknown year code XX"),
    ("'SE', 'SE'", "must be different"),
])
def test_promote_procedure_errors(admin_db, args, message):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute(f"CALL sp_promote_students({args}, @moved)")
    assert mysql_errno(exc) == 1644 and message in exc.value.args[1]


# --------------------------------------------------------------------------- account history
def test_sign_in_trigger_sets_last_login(admin_db):
    admin_db.begin()
    try:
        with admin_db.cursor() as cur:
            cur.execute("UPDATE student SET last_login_at = NULL WHERE student_id = 2")
            cur.execute("SELECT COUNT(*) FROM student_audit WHERE student_id = 2")
            audits = cur.fetchone()[0]
            cur.execute("INSERT INTO account_login (account_type, account_id, username, event) "
                        "VALUES ('STUDENT', 2, 'diya.patel', 'FAILED')")
            cur.execute("SELECT last_login_at FROM student WHERE student_id = 2")
            assert cur.fetchone() == (None,)                                     # a failed sign-in changes nothing
            cur.execute("INSERT INTO account_login (account_type, account_id, username, event) "
                        "VALUES ('STUDENT', 2, 'diya.patel', 'SIGN_IN')")
            cur.execute("SELECT ABS(TIMESTAMPDIFF(SECOND, s.last_login_at, l.created_at)) <= 1 "
                        "FROM student s, account_login l "
                        "WHERE s.student_id = 2 AND l.login_id = LAST_INSERT_ID()")
            assert cur.fetchone()[0] == 1
            cur.execute("INSERT INTO account_login (account_type, account_id, username, event) "
                        "VALUES ('STAFF', 3, 'aiyer', 'SIGN_IN')")
            cur.execute("SELECT last_login_at IS NOT NULL FROM faculty_admin WHERE faculty_admin_id = 3")
            assert cur.fetchone() == (1,)
            cur.execute("SELECT COUNT(*) FROM student_audit WHERE student_id = 2")
            assert cur.fetchone()[0] == audits                                    # sign-ins are not profile edits
    finally:
        admin_db.rollback()


def test_successful_event_needs_an_account(admin_db):
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO account_login (account_type, username, event) VALUES ('STUDENT', 'ghost', 'SIGN_IN')")
    assert mysql_errno(exc) == 3819
    with pytest.raises(pymysql.MySQLError) as exc, admin_db.cursor() as cur:
        cur.execute("INSERT INTO account_login (account_type, username, event) VALUES ('ROBOT', 'x', 'FAILED')")
    assert mysql_errno(exc) in (1265, 1366)


def test_sign_in_summary_view(admin_db):
    with admin_db.cursor() as cur:
        cur.execute("SELECT account_type, event, events FROM sign_in_summary_view")
        for account_type, event, events in cur.fetchall():
            assert events == scalar(admin_db, "SELECT COUNT(*) FROM account_login WHERE account_type = %s "
                                              "AND event = %s", (account_type, event))
