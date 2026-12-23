"""The registry of what the dashboard may show and change.

Only names listed here are ever turned into SQL identifiers; a table or column
name sent by the browser is used only after it matches this registry (tables)
or the table's live column list from information_schema (columns).

The registry holds behaviour, not data: which tables are editable, which
columns are filters, how to label a row in a dropdown. Every option shown in
the UI (years, roles, statuses, question types, foreign-key choices) is read
from the database at request time.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Effect:
    """Rows of another table that a trigger changes, shown after an operation."""
    label: str
    table: str
    key: str                 # column shared by both tables
    columns: tuple[str, ...]


@dataclass(frozen=True)
class Summary:
    view: str
    title: str
    label_columns: tuple[str, ...]   # columns that name one summary card
    order_by: str
    filter_column: str | None = None  # clicking a card sets this filter on the entity


@dataclass(frozen=True)
class ChoiceRules:
    """Where question types and answers live; the actual type values and the
    TRUE/FALSE values are read from the CHECK constraints in MySQL."""
    answer_column: str               # column holding the answer / answer key
    question_column: str | None      # FK to question when the entity is not question itself


@dataclass(frozen=True)
class SqlFile:
    """An editable data file in database/ kept in step with the entity's table (services/sqlfiles.py)."""
    file: str
    # FK column -> (table, key column, readable unique column): written as a sub-query, e.g.
    # (SELECT year_id FROM academic_year WHERE year_code = 'SE'), so the file is easy to edit
    lookups: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class Entity:
    name: str
    label: str
    table: str
    kind: str                        # "table" | "view" | "audit"
    group: str                       # heading in the Manage dropdown
    pk: tuple[str, ...]
    display: str                     # SQL expression naming one row (dropdowns, labels)
    default_sort: str
    default_direction: str = "asc"   # "desc" lists the newest rows first
    search: tuple[str, ...] = ()
    filters: tuple[str, ...] = ()
    hidden: tuple[str, ...] = ()     # never sent to the browser
    password_column: str | None = None
    readonly: tuple[str, ...] = ()   # maintained by MySQL, never written by the dashboard
    trigger_filled: dict[str, str] = field(default_factory=dict)
    audit: tuple[str, str] | None = None
    effects: tuple[Effect, ...] = ()
    summary: Summary | None = None
    choice_rules: ChoiceRules | None = None
    promote: bool = False
    sql_file: SqlFile | None = None

    @property
    def editable(self) -> bool:
        return self.kind == "table"


DATA, VIEWS, AUDIT = "Data", "Views (read-only)", "Audit logs (read-only)"
_HASH_NOTE = ("\n-- password_hash is a bcrypt hash. Every seeded account uses the hash of the demo\n"
              "-- password Password@123; copy it for a new row, then change the password on the dashboard.")
NEWEST_FIRST = "desc"

YEAR_SUMMARY = Summary("year_summary_view", "Students by academic year", ("year_code", "year_name"),
                       "sort_order", filter_column="year_id")

_ENTITIES = [
    # ------------------------------------------------------------------ data tables
    Entity("students", "Students", "student", "table", DATA, ("student_id",),
           "CONCAT(student_name, ' (', username, ')')", "student_id", NEWEST_FIRST,
           search=("student_name", "email", "username"), filters=("year_id",),
           hidden=("password_hash", "last_login_at"),   # students do not sign in, so last_login_at stays empty
           password_column="password_hash",
           readonly=("created_at", "last_login_at"), audit=("student_audit", "student_id"),
           summary=YEAR_SUMMARY, promote=True,
           sql_file=SqlFile("students.sql", {"year_id": ("academic_year", "year_id", "year_code")}, _HASH_NOTE)),
    Entity("faculty", "Faculty & admins", "faculty_admin", "table", DATA, ("faculty_admin_id",),
           "CONCAT(faculty_name, ' (', username, ')')", "faculty_admin_id", NEWEST_FIRST,
           search=("faculty_name", "email", "username"), filters=("role",),
           hidden=("password_hash",), password_column="password_hash", readonly=("created_at", "last_login_at"),
           summary=Summary("faculty_workload_view", "Workload", ("faculty_name", "role"), "faculty_admin_id"),
           sql_file=SqlFile("faculty.sql", note=_HASH_NOTE)),
    Entity("academic_years", "Academic years", "academic_year", "table", DATA, ("year_id",),
           "CONCAT(year_code, ' - ', year_name)", "sort_order", search=("year_code", "year_name"),
           summary=YEAR_SUMMARY),
    Entity("exams", "Exams", "exam", "table", DATA, ("exam_id",),
           "CONCAT('#', exam_id, ' ', title)", "exam_id",
           search=("title", "subject"), filters=("status", "created_by"),
           readonly=("total_marks", "created_at"), audit=("exam_audit", "exam_id")),
    Entity("questions", "Questions", "question", "table", DATA, ("question_id",),
           "CONCAT('#', question_id, ' ', LEFT(question_text, 70))", "question_id",
           search=("question_text", "correct_answer"), filters=("question_type", "created_by"),
           readonly=("created_at",),
           choice_rules=ChoiceRules(answer_column="correct_answer", question_column=None)),
    Entity("exam_questions", "Exam questions", "exam_question", "table", DATA, ("exam_id", "question_id"),
           "CONCAT('exam ', exam_id, ' / question ', question_id)", "exam_id",
           filters=("exam_id",),
           effects=(Effect("exam.total_marks recalculated by trg_exam_question_* triggers", "exam", "exam_id",
                           ("exam_id", "title", "total_marks")),)),
    Entity("attempts", "Attempts", "attempt", "table", DATA, ("attempt_id",),
           "CONCAT('#', attempt_id, ' ',"
           " (SELECT s.student_name FROM student s WHERE s.student_id = attempt.student_id),"
           " ' - ', (SELECT e.title FROM exam e WHERE e.exam_id = attempt.exam_id))", "attempt_id",
           filters=("exam_id", "status"), readonly=("started_at",)),
    Entity("answers", "Answers", "answer", "table", DATA, ("answer_id",),
           "CONCAT('#', answer_id)", "answer_id",
           search=("selected_answer",), filters=("exam_id",), readonly=("answered_at",),
           trigger_filled={"exam_id": "Leave empty: trg_answer_before_insert copies it from the attempt."},
           choice_rules=ChoiceRules(answer_column="selected_answer", question_column="question_id")),
    Entity("results", "Results", "result", "table", DATA, ("result_id",),
           "CONCAT('#', result_id)", "result_id",
           filters=("result_status",), readonly=("evaluated_at",),
           trigger_filled={
               "percentage": "Calculated by trg_result_before_insert/update from the marks and the exam total.",
               "result_status": "Calculated by trg_result_before_insert/update from the percentage and pass mark.",
           }),
    # ------------------------------------------------------------------ views
    Entity("student_year_view", "Students with year (student_year_view)", "student_year_view", "view", VIEWS,
           ("student_id",), "student_name", "student_id",
           search=("student_name", "email", "username"), filters=("year_code",), summary=YEAR_SUMMARY),
    Entity("year_summary_view", "Year summary (year_summary_view)", "year_summary_view", "view", VIEWS,
           ("year_id",), "year_code", "sort_order"),
    Entity("faculty_workload_view", "Faculty workload (faculty_workload_view)", "faculty_workload_view", "view",
           VIEWS, ("faculty_admin_id",), "faculty_name", "faculty_admin_id", filters=("role",)),
    Entity("exam_overview", "Exam overview (exam_overview)", "exam_overview", "view", VIEWS,
           ("exam_id",), "title", "exam_id", search=("title", "subject"), filters=("status",)),
    Entity("student_result_view", "Student results (student_result_view)", "student_result_view", "view", VIEWS,
           ("result_id",), "student_name", "result_id",
           search=("student_name", "exam_title"), filters=("exam_title", "result_status")),
    Entity("exam_performance_view", "Exam performance (exam_performance_view)", "exam_performance_view", "view",
           VIEWS, ("exam_id",), "title", "exam_id", filters=("status",)),
    # ------------------------------------------------------------------ audit logs
    Entity("sign_ins", "Sign-in log", "account_login", "audit", AUDIT, ("login_id",),
           "CONCAT('#', login_id, ' ', username)", "login_id", NEWEST_FIRST,
           search=("username", "ip_address"), filters=("account_type", "event"),
           summary=Summary("sign_in_summary_view", "Sign-ups and sign-ins", ("account_type", "event"),
                           "account_type")),
    Entity("student_audit", "Student audit log", "student_audit", "audit", AUDIT, ("audit_id",),
           "CONCAT('#', audit_id)", "audit_id", NEWEST_FIRST, filters=("action",)),
    Entity("exam_audit", "Exam audit log", "exam_audit", "audit", AUDIT, ("audit_id",),
           "CONCAT('#', audit_id)", "audit_id", NEWEST_FIRST, filters=("action",)),
]

ENTITIES: dict[str, Entity] = {e.name: e for e in _ENTITIES}
BY_TABLE: dict[str, Entity] = {e.table: e for e in _ENTITIES if e.kind == "table"}

# CHECK constraints from which the question rules are read (see catalog.choice_rules)
MCQ_CHECK = "chk_question_mcq_options"
TRUE_FALSE_CHECK = "chk_question_true_false"
ANSWER_KEY_CHECK = "chk_question_answer_key"
