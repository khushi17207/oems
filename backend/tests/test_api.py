"""API integration tests (FastAPI TestClient -> real MySQL).

Every write is confirmed with a direct SELECT, so the tests prove the backend changed,
not only that the endpoint answered.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from tests.conftest import PASSWORD, scalar, year_id

FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def tag() -> str:
    return uuid.uuid4().hex[:8]


def letters(n: int = 6) -> str:
    """A random alphabetic name part (student names may not contain digits)."""
    return "".join(chr(ord("a") + int(c, 16) % 26) for c in uuid.uuid4().hex[:n]).title()


def rows(client, h, entity, **params):
    r = client.get(f"/api/entities/{entity}/rows", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def insert(client, h, entity, values, status=201):
    r = client.post(f"/api/entities/{entity}/rows", headers=h, json={"values": values})
    assert r.status_code == status, r.text
    return r.json()


def update(client, h, entity, row_id, values, status=200):
    r = client.put(f"/api/entities/{entity}/rows/{row_id}", headers=h, json={"values": values})
    assert r.status_code == status, r.text
    return r.json()


def delete(client, h, entity, ids, status=200):
    r = client.request("DELETE", f"/api/entities/{entity}/rows", headers=h, json={"ids": ids})
    assert r.status_code == status, r.text
    return r.json()


def _all(conn, sql, args=None):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def errno(response_json) -> int | None:
    return response_json["error"]["details"].get("mysql_errno")


# --------------------------------------------------------------------------- health & auth
def test_health_checks_database(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"]["status"] == "up"
    assert r.headers["X-Request-ID"]


def test_admin_login_and_me(client, admin_h, admin_db):
    r = client.get("/api/auth/me", headers=admin_h)
    assert r.status_code == 200 and r.json()["role"] == "ADMIN"
    assert scalar(admin_db, "SELECT last_login_at IS NOT NULL FROM faculty_admin WHERE username = 'admin'") == 1


@pytest.mark.parametrize("username, password, status", [
    ("admin", "wrong-password", 401),
    ("rdeshpande", PASSWORD, 403),        # faculty accounts are data; only administrators sign in
    ("aarav.shah", PASSWORD, 401),        # students do not sign in at all
    ("nobody-here", PASSWORD, 401),
])
def test_login_rejected_and_logged(client, admin_db, username, password, status):
    before = scalar(admin_db, "SELECT COUNT(*) FROM account_login WHERE event = 'FAILED'")
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == status
    assert r.json()["error"]["code"] == ("admin_only" if status == 403 else "invalid_credentials")
    with admin_db.cursor() as cur:
        cur.execute("SELECT account_type, username, event FROM account_login ORDER BY login_id DESC LIMIT 1")
        assert cur.fetchone() == ("STAFF", username, "FAILED")
    assert scalar(admin_db, "SELECT COUNT(*) FROM account_login WHERE event = 'FAILED'") == before + 1


def test_sign_in_options_list_only_the_admin_demo_account(client):
    body = client.get("/api/auth/options").json()            # public: the sign-in page needs it
    assert [d["username"] for d in body["demo_accounts"]] == ["admin"]


def test_removed_interfaces_are_gone(client, admin_h):
    assert client.post("/api/auth/register", json={}).status_code in (404, 405)
    assert client.get("/api/me/profile", headers=admin_h).status_code == 404


def test_admin_sign_in_is_shown_in_the_sign_in_log(client, admin_h, admin_db):
    r = client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 200
    log = rows(client, admin_h, "sign_ins", page_size=1)["rows"][0]                # newest first
    assert (log["account_type"], log["username"], log["event"]) == ("STAFF", "admin", "SIGN_IN")
    summary = client.get("/api/entities/sign_ins/summary", headers=admin_h).json()
    assert summary["view"] == "sign_in_summary_view" and sum(r["events"] for r in summary["rows"]) == scalar(
        admin_db, "SELECT COUNT(*) FROM account_login")


def test_dashboard_requires_a_token(client):
    assert client.get("/api/entities").status_code == 401


# --------------------------------------------------------------------------- registry & schema
def test_entity_list(client, admin_h):
    admin = {e["name"]: e for e in client.get("/api/entities", headers=admin_h).json()}
    assert admin["students"]["can_write"] and admin["students"]["can_promote"]
    assert {e["kind"] for e in admin.values()} == {"table", "view", "audit"}
    assert not any(e["can_write"] for e in admin.values() if e["kind"] != "table")


def test_schema_comes_from_information_schema(client, admin_h, admin_db):
    s = client.get("/api/entities/faculty/schema", headers=admin_h).json()
    role = next(c for c in s["columns"] if c["name"] == "role")
    column_type = scalar(admin_db, "SELECT COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                                   "AND TABLE_NAME = 'faculty_admin' AND COLUMN_NAME = 'role'")
    assert role["input"] == "enum" and role["enum_values"] == re.findall(r"'([^']*)'", column_type)
    assert "password_hash" not in {c["name"] for c in s["columns"]}
    assert next(c for c in s["columns"] if c["name"] == "password")["write_only"]
    assert s["page_sizes"] and max(s["page_sizes"]) <= 200

    students = client.get("/api/entities/students/schema", headers=admin_h).json()
    year = next(c for c in students["columns"] if c["name"] == "year_id")
    assert year["input"] == "fk" and year["fk"]["entity"] == "academic_years"
    assert year["fk"]["option_count"] == scalar(admin_db, "SELECT COUNT(*) FROM academic_year")
    assert students["filters"] == [{"column": "year_id", "label": "Year", "kind": "fk"}]


def test_choice_rules_read_from_check_constraints(client, admin_h):
    rules = client.get("/api/entities/questions/schema", headers=admin_h).json()["choice_rules"]
    assert rules["options_type"] == "MCQ" and rules["options_column"] == "options"
    assert rules["true_false_type"] == "TRUE_FALSE" and rules["true_false_values"] == ["TRUE", "FALSE"]
    answers = client.get("/api/entities/answers/schema", headers=admin_h).json()
    assert answers["choice_rules"]["question_column"] == "question_id"
    exam = next(c for c in answers["columns"] if c["name"] == "exam_id")
    assert exam["fk"]["entity"] == "exams" and exam["note"]       # composite FK resolved, trigger fills it


def test_unknown_entity_and_view_writes(client, admin_h):
    assert client.get("/api/entities/nope/schema", headers=admin_h).status_code == 404
    r = client.post("/api/entities/year_summary_view/rows", headers=admin_h, json={"values": {"students": 1}})
    assert r.status_code == 405
    assert delete(client, admin_h, "student_audit", ["1"], status=405)["error"]["code"] == "read_only"


# --------------------------------------------------------------------------- reading
def test_year_filter_matches_database(client, admin_h, admin_db):
    se = year_id(admin_db, "SE")
    page = rows(client, admin_h, "students", **{"f.year_id": se, "page_size": 200})
    assert page["total"] == scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (se,))
    assert {r["year_id"] for r in page["rows"]} == {se}
    assert {r["_labels"]["year_id"] for r in page["rows"]} == {"SE - Second Year"}
    assert ":f0" in page["sql"] and "password_hash" not in page["sql"]
    fe = year_id(admin_db, "FE")
    assert rows(client, admin_h, "students", **{"f.year_id": fe})["total"] == scalar(
        admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (fe,))


def test_search_sort_and_paging(client, admin_h):
    found = rows(client, admin_h, "students", search="aarav.shah")
    assert found["total"] >= 1 and all("aarav" in (r["username"] + r["email"] + r["student_name"]).lower()
                                       for r in found["rows"])
    desc = rows(client, admin_h, "students", sort="student_id", direction="desc", page_size=5)
    ids = [r["student_id"] for r in desc["rows"]]
    assert ids == sorted(ids, reverse=True) and len(ids) == 5
    newest = rows(client, admin_h, "students", page_size=5)                         # default: newest first
    assert newest["direction"] == "desc" and newest["rows"][0]["student_id"] == ids[0]
    second = rows(client, admin_h, "students", sort="student_id", direction="asc", page=2, page_size=5)
    first = rows(client, admin_h, "students", sort="student_id", direction="asc", page_size=5)
    assert second["rows"][0]["student_id"] > first["rows"][-1]["student_id"]
    assert rows(client, admin_h, "students", sort="password_hash; DROP TABLE x")["sort"] == "student_id"
    r = client.get("/api/entities/students/rows", headers=admin_h, params={"f.nope": "1"})
    assert r.status_code == 422


def test_enum_and_distinct_filters(client, admin_h, admin_db):
    page = rows(client, admin_h, "exams", **{"f.status": "COMPLETED"})
    assert page["total"] == scalar(admin_db, "SELECT COUNT(*) FROM exam WHERE status = 'COMPLETED'")
    values = client.get("/api/entities/student_result_view/distinct/result_status", headers=admin_h).json()
    assert set(values) <= {"PASS", "FAIL"} and values


def test_options_and_year_lookup(client, admin_h, admin_db):
    years = client.get("/api/lookups/academic-years", headers=admin_h).json()
    with admin_db.cursor() as cur:
        cur.execute("SELECT year_id, CONCAT(year_code, ' - ', year_name) FROM academic_year ORDER BY sort_order")
        assert [(y["value"], y["label"]) for y in years] == [tuple(r) for r in cur.fetchall()]
    opts = client.get("/api/entities/attempts/options", headers=admin_h, params={"search": "1", "ids": ["7"]}).json()
    assert any(o["value"] == 7 for o in opts["items"]) and opts["total"] >= 1


def test_summaries(client, admin_h, admin_db):
    s = client.get("/api/entities/students/summary", headers=admin_h).json()
    assert s["view"] == "year_summary_view" and s["filter_column"] == "year_id"
    assert sum(r["students"] for r in s["rows"]) == scalar(admin_db, "SELECT COUNT(*) FROM student")
    assert "students" in s["metric_columns"] and "year_id" not in s["metric_columns"]
    workload = client.get("/api/entities/faculty/summary", headers=admin_h).json()
    assert workload["view"] == "faculty_workload_view" and len(workload["rows"]) == scalar(
        admin_db, "SELECT COUNT(*) FROM faculty_admin")


# --------------------------------------------------------------------------- CRUD per entity
def test_student_crud(client, admin_h, admin_db):
    t, se, te = tag(), year_id(admin_db, "SE"), year_id(admin_db, "TE")
    report = insert(client, admin_h, "students", {
        "student_name": f"  New {letters()} ", "year_id": se, "email": f"New.{t}@Example.com",
        "username": f"new_{t}", "password": "Secret2026x"})
    sid = report["changed_ids"][0]
    assert report["affected_rows"] == 1 and report["audit_rows"][0]["action"] == "INSERT"
    assert "Secret2026x" not in json.dumps(report)                  # password masked in the SQL panel
    with admin_db.cursor() as cur:
        cur.execute("SELECT student_name, email, year_id, password_hash LIKE '$2b$%%' FROM student "
                    "WHERE student_id = %s", (sid,))
        name, email, year, hashed = cur.fetchone()
    assert name == name.strip() and email == f"new.{t}@example.com" and year == se and hashed == 1
    assert report["stored_rows"][0]["email"] == email               # the row after the triggers ran

    report = update(client, admin_h, "students", sid, {"year_id": te})
    assert report["audit_rows"][-1]["changed_columns"] == "year_id"
    assert scalar(admin_db, "SELECT year_id FROM student WHERE student_id = %s", (sid,)) == te

    assert delete(client, admin_h, "students", [sid])["affected_rows"] == 1
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE student_id = %s", (sid,)) == 0
    assert scalar(admin_db, "SELECT action FROM student_audit WHERE student_id = %s ORDER BY audit_id DESC "
                            "LIMIT 1", (sid,)) == "DELETE"


def test_faculty_crud(client, admin_h, admin_db):
    t = tag()
    fid = insert(client, admin_h, "faculty", {"faculty_name": "Dr. Test", "email": f"f{t}@oems.edu",
                                              "username": f"f_{t}", "password": "Faculty2026x",
                                              "role": "FACULTY"})["changed_ids"][0]
    update(client, admin_h, "faculty", fid, {"role": "ADMIN"})
    assert scalar(admin_db, "SELECT role FROM faculty_admin WHERE faculty_admin_id = %s", (fid,)) == "ADMIN"
    r = client.post("/api/auth/login", json={"username": f"f_{t}", "password": "Faculty2026x"})
    assert r.status_code == 200                                     # the hash written by the API works
    delete(client, admin_h, "faculty", [fid])
    assert scalar(admin_db, "SELECT COUNT(*) FROM faculty_admin WHERE faculty_admin_id = %s", (fid,)) == 0


def test_academic_year_crud(client, admin_h, admin_db):
    yid = insert(client, admin_h, "academic_years",
                 {"year_code": "ME", "year_name": "Masters", "sort_order": 50})["changed_ids"][0]
    update(client, admin_h, "academic_years", yid, {"year_name": "Masters Year"})
    assert scalar(admin_db, "SELECT year_name FROM academic_year WHERE year_id = %s", (yid,)) == "Masters Year"
    bad = update(client, admin_h, "academic_years", yid, {"year_code": "me"}, status=422)
    assert errno(bad) == 3819
    delete(client, admin_h, "academic_years", [yid])
    assert scalar(admin_db, "SELECT COUNT(*) FROM academic_year WHERE year_id = %s", (yid,)) == 0


def test_exam_chain_crud(client, admin_h, admin_db):
    """exam -> exam_question -> attempt -> answer -> result, then delete in reverse order."""
    now = scalar(admin_db, "SELECT NOW()")
    exam = insert(client, admin_h, "exams", {
        "created_by": 2, "title": f"Chain {tag()}", "subject": "Testing",
        "exam_date": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
        "deadline": (now + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),
        "duration_minutes": 30, "status": "ACTIVE", "results_released": True})
    exam_id = exam["changed_ids"][0]
    assert exam["audit_rows"][0]["action"] == "INSERT"                     # exam_audit trigger

    question = insert(client, admin_h, "questions", {
        "created_by": 2, "question_text": "Pick B", "question_type": "MCQ", "options": ["A", "B", "C"],
        "marks": 2, "correct_answer": "B"})
    qid = question["changed_ids"][0]
    link = insert(client, admin_h, "exam_questions",
                  {"exam_id": exam_id, "question_id": qid, "question_order": 1, "marks_assigned": 2})
    assert link["changed_ids"] == [f"{exam_id}:{qid}"]
    assert link["trigger_effects"][0]["rows"][0]["total_marks"] == 2      # total maintained by trigger
    update(client, admin_h, "exam_questions", f"{exam_id}:{qid}", {"marks_assigned": 4})
    assert scalar(admin_db, "SELECT total_marks FROM exam WHERE exam_id = %s", (exam_id,)) == 4

    attempt_id = insert(client, admin_h, "attempts", {"student_id": 1, "exam_id": exam_id})["changed_ids"][0]
    assert scalar(admin_db, "SELECT status FROM attempt WHERE attempt_id = %s", (attempt_id,)) == "IN_PROGRESS"

    bad = insert(client, admin_h, "answers", {"attempt_id": attempt_id, "question_id": qid,
                                              "selected_answer": "Z"}, status=409)
    assert errno(bad) == 1644 and "not an option" in bad["error"]["message"]
    answer = insert(client, admin_h, "answers", {"attempt_id": attempt_id, "question_id": qid,
                                                 "selected_answer": "B", "marks_obtained": 4})
    answer_id = answer["changed_ids"][0]
    assert answer["stored_rows"][0]["exam_id"] == int(exam_id)          # filled by trg_answer_before_insert
    too_many = update(client, admin_h, "answers", answer_id, {"marks_obtained": 5}, status=409)
    assert "worth at most" in too_many["error"]["message"]

    result = insert(client, admin_h, "results", {"attempt_id": attempt_id, "marks_obtained": 3, "percentage": 1})
    stored = result["stored_rows"][0]
    assert stored["percentage"] == 75 and stored["result_status"] == "PASS"   # recomputed by the trigger

    blocked = update(client, admin_h, "exams", exam_id, {"status": "COMPLETED"})
    assert blocked["affected_rows"] == 1
    reopen = update(client, admin_h, "exams", exam_id, {"status": "ACTIVE"}, status=409)
    assert errno(reopen) == 1644

    used = delete(client, admin_h, "questions", [qid], status=409)        # still assigned to the exam
    assert errno(used) in (1451, 1217) and used["error"]["details"]["failed_id"] == qid

    # deleting the exam deletes what belongs to it (ON DELETE CASCADE): questions links, attempt, answer, result
    assert delete(client, admin_h, "exams", [exam_id])["affected_rows"] == 1
    for table, key, value in (("exam_question", "exam_id", exam_id), ("attempt", "attempt_id", attempt_id),
                              ("answer", "answer_id", answer_id), ("result", "attempt_id", attempt_id)):
        assert scalar(admin_db, f"SELECT COUNT(*) FROM {table} WHERE {key} = %s", (value,)) == 0, table
    assert delete(client, admin_h, "questions", [qid])["affected_rows"] == 1      # no longer used


@pytest.mark.parametrize("values, code, mysql", [
    ({"student_name": "Dup", "email": "aarav.shah@students.oems.edu", "username": "dup_api"}, 409, 1062),
    ({"student_name": "Robo 2000", "email": "robo@x.edu", "username": "robo_api"}, 409, 1644),
    ({"student_name": "Bad Mail", "email": "not-an-email", "username": "badmail_api"}, 422, 3819),
    ({"student_name": "Bad Year", "email": "bad.year@x.edu", "username": "badyear_api", "year_id": 999},
     409, (1452, 1216)),
])
def test_mysql_errors_are_readable(client, admin_h, admin_db, values, code, mysql):
    payload = {"year_id": year_id(admin_db, "SE"), "password": "Secret2026x", **values}
    body = insert(client, admin_h, "students", payload, status=code)
    assert errno(body) in (mysql if isinstance(mysql, tuple) else (mysql,)) and body["error"]["message"]


def test_client_side_validation(client, admin_h, admin_db):
    weak = insert(client, admin_h, "students", {"student_name": "Weak", "year_id": year_id(admin_db, "SE"),
                                                "email": "weak@x.edu", "username": "weak_api", "password": "short"},
                  status=422)
    assert weak["error"]["code"] == "validation_error"
    assert insert(client, admin_h, "students", {"student_id": 5}, status=422)["error"]["code"] == "validation_error"
    assert insert(client, admin_h, "students", {"nope": 1}, status=422)["error"]["code"] == "validation_error"


# --------------------------------------------------------------------------- bulk operations
def _students(client, admin_h, admin_db, n):
    se = year_id(admin_db, "SE")
    ids = []
    for _ in range(n):
        t = tag()
        ids.append(insert(client, admin_h, "students", {"student_name": f"Bulk {letters()}", "year_id": se,
                                                        "email": f"b{t}@x.edu", "username": f"b_{t}",
                                                        "password": "Secret2026x"})["changed_ids"][0])
    return ids


def test_bulk_delete_success(client, admin_h, admin_db):
    ids = _students(client, admin_h, admin_db, 3)
    report = delete(client, admin_h, "students", ids)
    assert report["affected_rows"] == 3 and len(report["statements"]) == 3      # one per row, one transaction
    assert scalar(admin_db, f"SELECT COUNT(*) FROM student WHERE student_id IN ({','.join(ids)})") == 0


def test_deleting_a_student_deletes_their_attempts_answers_and_results(client, admin_h, admin_db):
    sid = _students(client, admin_h, admin_db, 1)[0]
    exam_id, question_id = _all(admin_db, "SELECT a.exam_id, eq.question_id FROM attempt a "
                                          "JOIN exam_question eq USING (exam_id) WHERE a.status = 'IN_PROGRESS' "
                                          "ORDER BY a.attempt_id LIMIT 1")[0]
    attempt = insert(client, admin_h, "attempts", {"student_id": sid, "exam_id": exam_id})["changed_ids"][0]
    insert(client, admin_h, "answers", {"attempt_id": attempt, "question_id": question_id, "selected_answer": None})
    insert(client, admin_h, "results", {"attempt_id": attempt, "marks_obtained": 0})
    schema = client.get("/api/entities/students/schema", headers=admin_h).json()
    assert schema["deletes_with"] == ["Attempts", "Answers", "Results"]

    report = delete(client, admin_h, "students", [sid])
    assert report["affected_rows"] == 1 and report["audit_rows"][0]["action"] == "DELETE"
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE student_id = %s", (sid,)) == 0
    for table in ("attempt", "answer", "result"):
        assert scalar(admin_db, f"SELECT COUNT(*) FROM {table} WHERE attempt_id = %s", (attempt,)) == 0, table


def test_bulk_delete_rolls_back_when_one_row_is_blocked(client, admin_h, admin_db):
    free = insert(client, admin_h, "questions", {"created_by": 2, "question_text": "Unused question",
                                                 "question_type": "SHORT_ANSWER", "marks": 1,
                                                 "correct_answer": "Any"})["changed_ids"][0]
    used = str(scalar(admin_db, "SELECT MIN(question_id) FROM exam_question"))
    body = delete(client, admin_h, "questions", [free, used], status=409)
    assert body["error"]["details"]["failed_id"] == used and "rolled back" in body["error"]["message"]
    assert "exam_question" in body["error"]["message"]                       # says what still uses it
    assert scalar(admin_db, "SELECT COUNT(*) FROM question WHERE question_id = %s", (free,)) == 1
    delete(client, admin_h, "questions", [free])


def test_faculty_who_owns_exams_cannot_be_deleted(client, admin_h, admin_db):
    owner = str(scalar(admin_db, "SELECT MIN(created_by) FROM exam"))
    body = delete(client, admin_h, "faculty", [owner], status=409)
    assert errno(body) in (1451, 1217) and "exam" in body["error"]["message"]
    assert scalar(admin_db, "SELECT COUNT(*) FROM faculty_admin WHERE faculty_admin_id = %s", (owner,)) == 1


def test_bulk_update(client, admin_h, admin_db):
    ids = _students(client, admin_h, admin_db, 3)
    te = year_id(admin_db, "TE")
    r = client.post("/api/entities/students/bulk-update", headers=admin_h,
                    json={"ids": ids, "column": "year_id", "value": te})
    assert r.status_code == 200 and r.json()["affected_rows"] == 3
    assert scalar(admin_db, f"SELECT COUNT(DISTINCT year_id) FROM student WHERE student_id IN ({','.join(ids)})") == 1
    bad = client.post("/api/entities/students/bulk-update", headers=admin_h,
                      json={"ids": ids, "column": "student_name", "value": "Digit 9"})
    assert bad.status_code == 409 and errno(bad.json()) == 1644
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE student_name = 'Digit 9'") == 0
    delete(client, admin_h, "students", ids)


def test_promote_ticked_students_and_whole_year(client, admin_h, admin_db):
    ids = _students(client, admin_h, admin_db, 2)
    fe, se, be = year_id(admin_db, "FE"), year_id(admin_db, "SE"), year_id(admin_db, "BE")
    r = client.post("/api/students/promote", headers=admin_h, json={"to_year_id": be, "ids": ids})
    assert r.status_code == 200 and r.json()["affected_rows"] == 2
    assert scalar(admin_db, f"SELECT COUNT(*) FROM student WHERE year_id = %s AND student_id IN ({','.join(ids)})",
                  (be,)) == 2

    in_be = scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (be,))
    moved = [str(r[0]) for r in _all(admin_db, "SELECT student_id FROM student WHERE year_id = %s", (be,))]
    r = client.post("/api/students/promote", headers=admin_h, json={"to_year_id": fe, "from_year_id": be})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["affected_rows"] == in_be and "CALL sp_promote_students" in body["statements"][0]["sql"]
    assert body["audit_total"] == in_be and len(body["audit_rows"]) <= 50
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE year_id = %s", (be,)) == 0

    same = client.post("/api/students/promote", headers=admin_h, json={"to_year_id": se, "from_year_id": se})
    assert same.status_code == 409 and "must be different" in same.json()["error"]["message"]
    assert client.post("/api/students/promote", headers=admin_h, json={"to_year_id": se, "ids": []}).status_code == 422
    client.post("/api/students/promote", headers=admin_h, json={"to_year_id": be, "ids": moved})   # put back
    delete(client, admin_h, "students", ids)


def test_recent_changes_lists_audit_rows(client, admin_h, admin_db):
    sid = _students(client, admin_h, admin_db, 1)[0]
    latest = [c for c in client.get("/api/recent-changes", headers=admin_h, params={"limit": 20}).json()
              if c["entity"] == "students"]
    assert str(latest[0]["row_id"]) == sid and latest[0]["action"] == "INSERT"
    delete(client, admin_h, "students", [sid])


# --------------------------------------------------------------------------- SQL data files
def _file(name: str) -> Path:
    from app.core.config import get_settings

    return get_settings().sql_files_path / name


def test_dashboard_changes_rewrite_the_sql_file_and_the_log(client, admin_h, admin_db):
    t = tag()
    sid = insert(client, admin_h, "students", {"student_name": f"File {letters()}", "year_id": year_id(admin_db, "FE"),
                                               "email": f"f{t}@x.edu", "username": f"file_{t}",
                                               "password": "Secret2026x"})["changed_ids"][0]
    content = client.get("/api/sql-files/students", headers=admin_h).json()["content"]
    line = next(row for row in content.splitlines() if row.startswith(f" ({sid}, "))
    assert f"'file_{t}'" in line and "year_code = 'FE'" in line                 # year written as a look-up
    log = _file("dml_log.sql").read_text()
    assert f"'f{t}@x.edu'" in log and "INSERT INTO `student`" in log and "Secret2026x" not in log

    update(client, admin_h, "students", sid, {"student_name": "Renamed Student"})
    assert "'Renamed Student'" in _file("students.sql").read_text()
    delete(client, admin_h, "students", [sid])
    assert f" ({sid}, " not in _file("students.sql").read_text()
    assert f"DELETE FROM `student` WHERE `student_id` = {sid};" in _file("dml_log.sql").read_text()

    info = client.get("/api/sql-files/faculty", headers=admin_h).json()
    assert info["file"] == "faculty.sql" and "'admin@oems.edu'" in info["content"]
    assert client.get("/api/sql-files/exams", headers=admin_h).status_code == 404


def test_loading_the_sql_file_applies_hand_edits(client, admin_h, admin_db):
    target_id, removed_id = _students(client, admin_h, admin_db, 2)        # the file is rewritten after each
    path = _file("students.sql")
    lines = path.read_text().splitlines()
    at = {row.split(",")[0][2:]: i for i, row in enumerate(lines) if row.startswith(" (")}
    lines[at[target_id]] = re.sub(r"^ \((\d+), '[^']*'", r" (\1, 'Hand Edited'", lines[at[target_id]])
    t = tag()
    demo_hash = "$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m"
    lines[at[removed_id]] = (f" (9000, 'From The File', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), "
                             f"'file{t}@x.edu', 'file{t}', '{demo_hash}', NOW(), NULL)"
                             + lines[at[removed_id]][-1])                     # keep its ',' or ';'
    path.write_text("\n".join(lines) + "\n")

    r = client.post("/api/sql-files/students/load", headers=admin_h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["inserted"], body["updated"], body["deleted"]) == (1, 1, 1)
    assert scalar(admin_db, "SELECT student_name FROM student WHERE student_id = %s", (target_id,)) == "Hand Edited"
    assert scalar(admin_db, "SELECT COUNT(*) FROM student WHERE student_id = %s", (removed_id,)) == 0
    assert scalar(admin_db, "SELECT email FROM student WHERE student_id = 9000") == f"file{t}@x.edu"
    assert {a["action"] for a in body["audit_rows"]} == {"INSERT", "UPDATE", "DELETE"}   # the triggers saw it all
    data_rows = [row for row in path.read_text().splitlines() if row.startswith(" (")]
    assert not any("NOW()" in row for row in data_rows)                    # rewritten from the table
    delete(client, admin_h, "students", [target_id, "9000"])


@pytest.mark.parametrize("edit, status, message", [
    (lambda text: text + "\nDELETE FROM student;\n", 422, "only INSERT INTO student"),
    (lambda text: re.sub(r"^ \((\d+), '[^']*'", r" (\1, 'Agent 007'", text, count=1, flags=re.M),
     409, "cannot contain digits"),                                           # refused by the trigger
])
def test_a_bad_sql_file_changes_nothing(client, admin_h, admin_db, edit, status, message):
    client.get("/api/sql-files/students", headers=admin_h)
    path = _file("students.sql")
    original = path.read_text()
    before = scalar(admin_db, "SELECT COUNT(*) FROM student")
    path.write_text(edit(original))
    try:
        r = client.post("/api/sql-files/students/load", headers=admin_h)
        assert r.status_code == status and message in r.json()["error"]["message"]
        assert scalar(admin_db, "SELECT COUNT(*) FROM student") == before
    finally:
        path.write_text(original)


# --------------------------------------------------------------------------- frontend: no hard-coded data
DB_LITERALS = ("FE", "SE", "TE", "BE", "MCQ", "TRUE_FALSE", "SHORT_ANSWER", "LONG_ANSWER", "SCHEDULED", "ACTIVE",
               "COMPLETED", "CANCELLED", "IN_PROGRESS", "SUBMITTED", "EVALUATED", "PASS", "FAIL", "ADMIN", "FACULTY",
               "First Year", "Second Year", "Third Year", "Final Year", "STUDENT", "STAFF", "REGISTER",
               "SIGN_IN")


def test_frontend_has_no_hardcoded_option_lists():
    """Every dropdown / radio / checkbox option must come from the API, never from the source code."""
    sources = [p for p in FRONTEND_SRC.rglob("*.ts*") if "test" not in p.parts]
    assert sources, f"frontend sources not found under {FRONTEND_SRC}"
    pattern = re.compile(r"""(['"`])(%s)\1""" % "|".join(map(re.escape, DB_LITERALS)))
    offenders = [f"{p.relative_to(FRONTEND_SRC)}:{n}: {line.strip()}"
                 for p in sources for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if pattern.search(line)]
    assert offenders == []
    hardcoded_options = [f"{p.relative_to(FRONTEND_SRC)}" for p in sources
                         if re.search(r"<option[^>]*value=['\"][^'\"]", p.read_text(encoding="utf-8"))]
    assert hardcoded_options == []
