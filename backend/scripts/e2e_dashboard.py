"""Browser end-to-end check of the dashboard, each step confirmed with a MySQL SELECT.

Needs the API on :8000, Vite on :5173 and a freshly seeded database (init_db.py --reset --yes).
Run from backend/:  .venv/bin/python scripts/e2e_dashboard.py [--shots DIR]

Uses Playwright (pip install playwright; the browser must already be installed).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import DATABASE_DIR  # noqa: E402
from app.db.engines import app_engine  # noqa: E402

BASE = "http://127.0.0.1:5173"
PASSWORD = "Password@123"


class Check:
    def __init__(self, shots: Path | None):
        self.shots = shots
        self.passed = 0

    @staticmethod
    def sql(sql: str, **params):
        with app_engine().connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql), params)]

    def ok(self, label: str, condition: bool, detail: object = ""):
        if not condition:
            raise AssertionError(f"FAILED: {label} {detail}")
        self.passed += 1
        print(f"  ok  {label}")

    def shot(self, page: Page, name: str):
        if self.shots:
            page.screenshot(path=str(self.shots / f"{name}.png"))


def dialog(page: Page):
    return page.get_by_role("dialog")


def toast(page: Page, pattern: str):
    expect(page.get_by_text(re.compile(pattern)).last).to_be_visible()


def tick(page: Page, row_id: str):
    page.get_by_label(f"Select row {row_id}", exact=True).check()


def search(page: Page, value: str):
    page.get_by_label("Search", exact=True).fill(value)
    page.wait_for_url(re.compile(r"[?&]q="))
    page.wait_for_load_state("networkidle")


def open_view(page: Page, query: str):
    page.goto(f"{BASE}/?{query}")
    page.wait_for_load_state("networkidle")
    expect(page.locator("table")).to_be_visible()


def open_login(page: Page):
    page.goto(f"{BASE}/login")
    page.evaluate("sessionStorage.clear()")
    page.goto(f"{BASE}/login")
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()


def sign_in(page: Page, username: str):
    open_login(page)
    page.get_by_label("Username or e-mail").fill(username)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()


def accounts(page: Page, c: Check):
    print("Sign-in: administrators only")
    sign_in(page, "rdeshpande")
    expect(page.get_by_role("alert")).to_contain_text("Only administrators can sign in")
    c.ok("a faculty account is refused and logged as FAILED",
         c.sql("SELECT event FROM account_login WHERE username = 'rdeshpande' ORDER BY login_id DESC LIMIT 1")
         == [("FAILED",)])
    c.ok("no sign-up and no account-type switch on the sign-in page",
         page.get_by_text("Create an account").count() == 0
         and page.get_by_role("radiogroup", name="Account type").count() == 0)
    open_login(page)
    page.get_by_role("button", name=re.compile(r"· admin$")).click()
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("table")).to_be_visible()
    c.ok("the demo admin account signs in to the dashboard",
         c.sql("SELECT event FROM account_login WHERE username = 'admin' ORDER BY login_id DESC LIMIT 1")
         == [("SIGN_IN",)])
    c.shot(page, "00-dashboard")


def sql_file(page: Page, c: Check):
    print("students.sql stays in step with the table")
    path = DATABASE_DIR / "students.sql"
    open_view(page, "entity=students")
    panel = page.get_by_role("region", name="SQL file")
    expect(panel).to_contain_text("students.sql")
    c.ok("the SQL file panel shows the file", "INSERT INTO student" in panel.inner_text())

    page.get_by_role("button", name="Add new").click()
    d = dialog(page)
    d.get_by_label("Student name").fill("Nisha Rao")
    d.get_by_label("Year").select_option(label="FE - First Year")
    d.get_by_label("Email").fill("nisha.rao@students.oems.edu")
    d.get_by_label("Username").fill("nisha.rao")
    d.get_by_label("Password").fill("Nisha2026pass")
    d.get_by_role("button", name="Insert row").click()
    toast(page, r"Inserted 1 row in students")
    sid = c.sql("SELECT student_id FROM student WHERE username = 'nisha.rao'")[0][0]
    c.ok("insert on the dashboard added the row to students.sql",
         f" ({sid}, 'Nisha Rao', (SELECT year_id FROM academic_year WHERE year_code = 'FE')" in path.read_text())
    c.ok("and the INSERT to dml_log.sql", "'nisha.rao@students.oems.edu'" in (DATABASE_DIR / "dml_log.sql").read_text())
    expect(panel).to_contain_text("Nisha Rao")
    c.shot(page, "00-sql-file-after-insert")

    text = path.read_text()
    path.write_text(text.replace("'Nisha Rao'", "'Nisha R. Rao'"))     # edit the file by hand
    panel.get_by_role("button", name="Re-read file").click()
    panel.get_by_role("button", name="Load file into database").click()
    dialog(page).get_by_role("button", name="Load file").click()
    toast(page, r"Applied 1 row in students")
    c.ok("a hand edit of students.sql was loaded into the table",
         c.sql("SELECT student_name FROM student WHERE student_id = :s", s=sid) == [("Nisha R. Rao",)])
    expect(page.get_by_role("cell", name="Nisha R. Rao")).to_be_visible()

    search(page, "nisha.rao")
    tick(page, str(sid))
    page.get_by_role("button", name=re.compile(r"Delete selected \(1\)")).click()
    dialog(page).get_by_role("button", name="Delete 1").click()
    toast(page, r"Deleted 1 row in students")
    c.ok("delete on the dashboard removed the row from students.sql", f" ({sid}, " not in path.read_text())


def students(page: Page, c: Check):
    print("Students")
    open_view(page, "entity=students")
    page.get_by_label("Year", exact=True).select_option(label="SE - Second Year")
    page.wait_for_url(re.compile(r"f\.year_id=\d+"))
    page.wait_for_load_state("networkidle")
    se_id = c.sql("SELECT year_id FROM academic_year WHERE year_code = 'SE'")[0][0]
    for other in ("FE - First Year", "TE - Third Year", "BE - Final Year"):
        expect(page.get_by_role("cell", name=other, exact=True)).to_have_count(0)
    c.ok("SE filter shows only SE students", page.get_by_role("cell", name="SE - Second Year", exact=True).count() > 0)
    c.shot(page, "01-students-se")

    # insert (Year is pre-filled from the SE filter)
    page.get_by_role("button", name="Add new").click()
    d = dialog(page)
    d.get_by_label("Student name").fill("  Meera Kulkarni  ")
    d.get_by_label("Email").fill("Meera.K@Example.COM")
    d.get_by_label("Username").fill("meera.k")
    d.get_by_label("Password").fill("Exam2026pass")
    c.ok("form pre-selects the filtered year", d.get_by_label("Year").input_value() == str(se_id))
    d.get_by_role("button", name="Insert row").click()
    toast(page, r"Inserted 1 row in students")
    row = c.sql("SELECT student_id, student_name, email, year_id FROM student WHERE username = 'meera.k'")
    c.ok("insert stored (trigger trimmed name, lower-cased email)",
         row and row[0][1:] == ("Meera Kulkarni", "meera.k@example.com", se_id), row)
    sid = str(row[0][0])
    c.ok("student_audit has the INSERT",
         c.sql("SELECT action FROM student_audit WHERE student_id = :s", s=sid) == [("INSERT",)])
    expect(page.get_by_text("Trigger activity")).to_be_visible()
    c.shot(page, "02-student-inserted")

    # edit
    search(page, "meera.k")
    tick(page, sid)
    page.get_by_role("button", name="Edit selected").click()
    d = dialog(page)
    d.get_by_label("Student name").fill("Meera Joshi")
    d.get_by_label("Year").select_option(label="TE - Third Year")
    d.get_by_role("button", name="Save changes").click()
    toast(page, r"Updated 1 row in students")
    c.ok("update stored", c.sql("SELECT s.student_name, y.year_code FROM student s JOIN academic_year y "
                               "USING (year_id) WHERE student_id = :s", s=sid) == [("Meera Joshi", "TE")])

    # invalid edit -> trigger rejects, table unchanged
    page.get_by_label("Year", exact=True).select_option(index=0)
    page.wait_for_load_state("networkidle")
    tick(page, sid)
    page.get_by_role("button", name="Edit selected").click()
    d = dialog(page)
    d.get_by_label("Student name").fill("Meera 2")
    d.get_by_role("button", name="Save changes").click()
    alert = d.get_by_role("alert")
    expect(alert).to_contain_text("cannot contain digits")
    expect(alert).to_contain_text("MySQL error 1644")
    c.shot(page, "03-student-trigger-error")
    d.get_by_role("button", name="Cancel").click()
    c.ok("rejected edit left the row unchanged",
         c.sql("SELECT student_name FROM student WHERE student_id = :s", s=sid) == [("Meera Joshi",)])

    # delete one row
    search(page, "meera.k")
    tick(page, sid)
    page.get_by_role("button", name=re.compile(r"Delete selected \(1\)")).click()
    dialog(page).get_by_role("button", name="Delete 1").click()
    toast(page, r"Deleted 1 row in students")
    c.ok("delete removed the row", c.sql("SELECT COUNT(*) FROM student WHERE student_id = :s", s=sid) == [(0,)])
    c.ok("student_audit has the DELETE",
         c.sql("SELECT action FROM student_audit WHERE student_id = :s ORDER BY audit_id DESC LIMIT 1",
               s=sid) == [("DELETE",)])

    # a student with attempts: the delete now works and takes the attempts, answers and results with it
    sid, attempts = c.sql("SELECT student_id, COUNT(*) FROM attempt GROUP BY student_id ORDER BY student_id LIMIT 1")[0]
    username = c.sql("SELECT username FROM student WHERE student_id = :s", s=sid)[0][0]
    open_view(page, f"entity=students&q={username}")
    tick(page, str(sid))
    page.get_by_role("button", name=re.compile(r"Delete selected \(1\)")).click()
    expect(dialog(page)).to_contain_text("are deleted with them")
    c.shot(page, "04-delete-with-attempts")
    dialog(page).get_by_role("button", name="Delete 1").click()
    toast(page, r"Deleted 1 row in students")
    c.ok(f"student {sid} and their {attempts} attempts were deleted",
         c.sql("SELECT COUNT(*) FROM student WHERE student_id = :s", s=sid) == [(0,)]
         and c.sql("SELECT COUNT(*) FROM attempt WHERE student_id = :s", s=sid) == [(0,)])

    # a question used in an exam is still protected: the whole batch is rolled back
    open_view(page, "entity=questions&sort=question_id&dir=asc")
    tick(page, "1")
    tick(page, "2")
    page.get_by_role("button", name=re.compile(r"Delete selected \(2\)")).click()
    dialog(page).get_by_role("button", name="Delete 2").click()
    expect(dialog(page).get_by_role("alert")).to_contain_text("still used by")
    c.shot(page, "04-delete-blocked-rolled-back")
    dialog(page).get_by_role("button", name="Cancel").click()
    c.ok("blocked delete removed nothing", c.sql("SELECT COUNT(*) FROM question WHERE question_id IN (1, 2)") == [(2,)])


def faculty(page: Page, c: Check):
    print("Faculty")
    open_view(page, "entity=faculty")
    page.get_by_role("radio", name="FACULTY", exact=True).click()
    page.wait_for_url(re.compile(r"f\.role=FACULTY"))
    expect(page.get_by_role("cell", name="ADMIN", exact=True)).to_have_count(0)
    c.ok("role filter shows only FACULTY rows", page.get_by_role("cell", name="FACULTY", exact=True).count() > 0)
    page.get_by_role("button", name="Add new").click()
    d = dialog(page)
    d.get_by_label("Faculty name").fill("Dr. Kavita Rao")
    d.get_by_label("Email").fill("kavita.rao@oems.edu")
    d.get_by_label("Username").fill("krao")
    d.get_by_label("Password").fill("Faculty2026x")
    d.get_by_role("radio", name="FACULTY").check()
    d.get_by_role("button", name="Insert row").click()
    toast(page, r"Inserted 1 row in faculty")
    row = c.sql("SELECT faculty_admin_id, role FROM faculty_admin WHERE username = 'krao'")
    c.ok("faculty inserted", row and row[0][1] == "FACULTY", row)
    fid = str(row[0][0])
    search(page, "krao")
    tick(page, fid)
    page.get_by_role("button", name="Edit selected").click()
    d = dialog(page)
    d.get_by_role("radio", name="ADMIN").check()
    d.get_by_role("button", name="Save changes").click()
    toast(page, r"Updated 1 row in faculty")
    c.ok("faculty role updated",
         c.sql("SELECT role FROM faculty_admin WHERE faculty_admin_id = :f", f=fid) == [("ADMIN",)])
    page.get_by_role("radio", name="ADMIN", exact=True).click()
    page.wait_for_url(re.compile(r"f\.role=ADMIN"))
    page.wait_for_load_state("networkidle")
    tick(page, fid)
    page.get_by_role("button", name=re.compile(r"Delete selected \(1\)")).click()
    dialog(page).get_by_role("button", name="Delete 1").click()
    toast(page, r"Deleted 1 row in faculty")
    c.ok("faculty deleted", c.sql("SELECT COUNT(*) FROM faculty_admin WHERE faculty_admin_id = :f", f=fid) == [(0,)])


def answers(page: Page, c: Check):
    print("Answers")
    attempt_id, exam_id, question_id, options = c.sql("""
        SELECT a.attempt_id, a.exam_id, q.question_id, q.options
          FROM attempt a JOIN exam_question eq ON eq.exam_id = a.exam_id
          JOIN question q ON q.question_id = eq.question_id
         WHERE a.status = 'IN_PROGRESS' AND q.question_type = 'MCQ'
           AND NOT EXISTS (SELECT 1 FROM answer x WHERE x.attempt_id = a.attempt_id AND x.question_id = q.question_id)
         ORDER BY a.attempt_id, q.question_id LIMIT 1""")[0]
    first_option = json.loads(options)[0]
    open_view(page, "entity=answers")
    page.get_by_role("button", name="Add new").click()
    d = dialog(page)
    if d.get_by_label("Search Attempt").count():          # shown only for more than 100 attempts
        d.get_by_label("Search Attempt").fill(str(attempt_id))
    d.get_by_label("Attempt", exact=True).select_option(str(attempt_id))
    d.get_by_label("Question", exact=True).select_option(str(question_id))
    d.get_by_role("radio", name=first_option, exact=True).check()
    c.shot(page, "05-answer-form")
    d.get_by_role("button", name="Insert row").click()
    toast(page, r"Inserted 1 row in answers")
    row = c.sql("SELECT answer_id, exam_id, selected_answer FROM answer WHERE attempt_id = :a AND question_id = :q",
                a=attempt_id, q=question_id)
    c.ok("answer inserted; trigger filled exam_id from the attempt", row and row[0][1:] == (exam_id, first_option), row)
    aid = str(row[0][0])

    open_view(page, "entity=answers&sort=answer_id&dir=desc")
    tick(page, aid)
    page.get_by_role("button", name="Edit selected").click()
    d = dialog(page)
    d.get_by_role("radio", name="Other value…").check()
    d.get_by_label("Selected answer (other value)").fill("Banana")
    d.get_by_role("button", name="Save changes").click()
    expect(d.get_by_role("alert")).to_contain_text("is not an option of question")
    expect(d.get_by_role("alert")).to_contain_text("MySQL error 1644")
    c.shot(page, "06-answer-rejected")
    d.get_by_role("button", name="Cancel").click()
    c.ok("invalid answer rejected, row unchanged",
         c.sql("SELECT selected_answer FROM answer WHERE answer_id = :a", a=aid) == [(first_option,)])

    tick(page, aid)
    page.get_by_role("button", name=re.compile(r"Delete selected \(1\)")).click()
    dialog(page).get_by_role("button", name="Delete 1").click()
    toast(page, r"Deleted 1 row in answers")
    c.ok("answer deleted", c.sql("SELECT COUNT(*) FROM answer WHERE answer_id = :a", a=aid) == [(0,)])


def promote(page: Page, c: Check):
    print("Promotion")
    open_view(page, "entity=students")
    page.get_by_role("button", name="Promote").click()
    d = dialog(page)
    d.get_by_label("Move from year").select_option(label="BE - Final Year")
    d.get_by_label("Move to year").select_option(label="FE - First Year")
    count = "SELECT COUNT(*) FROM student JOIN academic_year USING (year_id) WHERE year_code = :y"
    in_be, in_fe = c.sql(count, y="BE")[0][0], c.sql(count, y="FE")[0][0]
    d.get_by_role("button", name="Move students").click()
    toast(page, rf"Moved {in_be} rows in students")
    c.ok("sp_promote_students moved the whole year",
         c.sql(count, y="FE")[0][0] == in_fe + in_be and c.sql(count, y="BE")[0][0] == 0)
    c.ok("students.sql shows the new years",
         "year_code = 'BE'" not in (DATABASE_DIR / "students.sql").read_text())
    c.shot(page, "07-promoted")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shots", type=Path, help="folder for screenshots")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    c = Check(args.shots)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        page.set_default_timeout(10_000)
        for step in (accounts, sql_file, students, faculty, answers, promote):
            try:
                step(page, c)
            except Exception:
                c.shot(page, f"failed-{step.__name__}")
                raise
        browser.close()
    print(f"{c.passed} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
