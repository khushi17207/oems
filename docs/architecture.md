# OEMS — architecture and data model

## System architecture

```mermaid
flowchart LR
    subgraph Browser
        UI["React + TypeScript (Vite)<br/>administrator sign-in · one dashboard"]
    end
    subgraph API["FastAPI (Python)"]
        MW["middleware<br/>request id · size limit · JSON logs"]
        R["routers<br/>auth · me · dashboard · system"]
        REG["registry<br/>which tables / views may be used"]
        CAT["catalog<br/>columns, ENUMs, FKs, CHECK rules<br/>from information_schema"]
        CRUD["crud<br/>bound-parameter SQL, transactions,<br/>audit + trigger report"]
    end
    subgraph MySQL["MySQL 8 (InnoDB)"]
        DB[("oems_db<br/>tables · views · triggers · procedures")]
    end
    UI -- "JSON /api (JWT)" --> MW --> R
    R --> REG
    R --> CAT -- "oems_app" --> DB
    R --> CRUD -- "oems_app" --> DB
```

The browser never talks to MySQL. The API uses one least-privilege account:

| Account | Privileges | Used for |
|---|---|---|
| `oems_app` | SELECT, INSERT, UPDATE, DELETE, EXECUTE, CREATE TEMPORARY TABLES on `oems_db` | everything the running API does (temporary tables stage a SQL file while it is loaded) |
| administrator (root) | everything | `scripts/init_db.py` and the test suite only — never the running API |

`oems_app` cannot create, alter or drop anything, so it cannot remove a trigger, a view or
a constraint. Every rule below is therefore enforced by MySQL, whatever the API sends.

## How the dashboard stays data-driven

Nothing the dashboard offers is written into the frontend:

| UI element | Where it comes from |
|---|---|
| "Manage" dropdown (tables, views, audit logs) | `GET /api/entities` — the registry in `backend/app/services/registry.py` |
| table columns, labels, input types, required fields | `GET /api/entities/{name}/schema` — `information_schema.COLUMNS` |
| ENUM radios / dropdowns (role, status, question type…) | the column's `COLUMN_TYPE`, e.g. `enum('FACULTY','ADMIN')` |
| foreign-key dropdowns (Year, Exam, Attempt…) | `information_schema.KEY_COLUMN_USAGE` → rows of the referenced table (`/options`) |
| year dropdowns | the `academic_year` table (`/api/lookups/academic-years`) |
| MCQ options editor, TRUE/FALSE radios, "no answer key" rule | parsed from the CHECK constraints `chk_question_mcq_options`, `chk_question_true_false`, `chk_question_answer_key` |
| summary cards | the summary view registered for the entity (`year_summary_view`, `faculty_workload_view`) |
| page sizes | the server setting `MAX_PAGE_SIZE` |
| student and faculty rows | `database/students.sql` and `database/faculty.sql`, loaded into the tables |
| demo account on the sign-in page | the first `faculty_admin` row with role ADMIN (development only) |

Adding a row to `academic_year`, a value to an ENUM or a new faculty member therefore
appears in the dashboard without any code change. A test
(`test_frontend_has_no_hardcoded_option_lists`) scans the frontend source for database
values to keep it that way.

Table and column names never come from the request: table names come from the
registry, column names from `information_schema`, and both are back-quoted. Every value
is a bound parameter.

## A write, step by step

```mermaid
sequenceDiagram
    participant U as Admin (browser)
    participant A as FastAPI
    participant M as MySQL
    U->>A: PUT /api/entities/students/rows/42 {"values": {"year_id": 3}}
    A->>A: validate column names and types against information_schema
    A->>M: START TRANSACTION
    A->>M: SELECT MAX(audit_id) FROM student_audit
    A->>M: UPDATE student SET year_id = :year_id WHERE student_id = :k_student_id
    Note over M: trg_student_before_update tidies / checks the row<br/>trg_student_after_update writes student_audit
    A->>M: SELECT the stored row; SELECT new student_audit rows
    A->>M: COMMIT (any error → ROLLBACK, nothing changes)
    A->>A: append the UPDATE (values filled in) to database/dml_log.sql
    A->>M: SELECT every student row → rewrite database/students.sql
    A-->>U: {affected_rows, statements[sql, params], stored_rows, audit_rows, trigger_effects}
    U->>A: reload the table, summary, SQL file panel and recent changes
```

## Students and faculty in editable SQL files

`database/students.sql` and `database/faculty.sql` hold one INSERT with every row of their
table (`services/sqlfiles.py`; registry field `sql_file`). They are the seed data
(`init_db.py` loads them) and stay in step with the tables both ways:

```mermaid
flowchart LR
    F["database/students.sql<br/>(edit in any editor)"]
    T[("student table<br/>constraints + triggers")]
    L["database/dml_log.sql"]
    T -- "after every dashboard write:<br/>rewrite from the table" --> F
    F -- "Load file into database / sync_sql.py load:<br/>stage in a TEMPORARY table, then<br/>DELETE missing · UPDATE changed · INSERT new<br/>in one transaction" --> T
    T -. "every statement, values filled in" .-> L
```

Loading accepts only `INSERT INTO <table>` statements. The rows are inserted into a
session-only copy of the table, compared with the real table by primary key, and applied
with three statements through the real table — so CHECK constraints, UNIQUE keys, foreign
keys and the student triggers (name rules, `student_audit`) apply exactly as for a dashboard
edit. Any refusal rolls the whole load back.

A bulk delete runs one `DELETE` per row inside **one** transaction. Rows that belong to a
deleted student, exam or attempt go with it (`ON DELETE CASCADE`; the delete dialog lists
those tables, read from `information_schema.REFERENTIAL_CONSTRAINTS`). If MySQL refuses any
row (error 1451 / 1217: a protected row is still referenced), the whole batch is rolled back
and the response names the row and what still uses it.

MySQL errors are returned readably with their number:

| errno | HTTP | Meaning |
|---|---|---|
| 1644 | 409 | `SIGNAL` from a trigger or procedure (the message is the trigger's own text) |
| 3819 | 422 | a CHECK constraint failed |
| 1062 | 409 | duplicate value in a UNIQUE key |
| 1451 / 1217 | 409 | row still referenced by another table |
| 1452 / 1216 | 409 | the referenced row does not exist |
| 1048 / 1364 | 422 | a required value is missing |

## Entity–relationship diagram

```mermaid
erDiagram
    ACADEMIC_YEAR ||--o{ STUDENT : "groups"
    FACULTY_ADMIN ||--o{ EXAM : creates
    FACULTY_ADMIN ||--o{ QUESTION : authors
    EXAM ||--o{ EXAM_QUESTION : contains
    QUESTION ||--o{ EXAM_QUESTION : "assigned in"
    STUDENT ||--o{ ATTEMPT : makes
    EXAM ||--o{ ATTEMPT : "attempted in"
    ATTEMPT ||--o{ ANSWER : has
    EXAM_QUESTION ||--o{ ANSWER : "answered by"
    ATTEMPT ||--o| RESULT : "evaluated as"
    EXAM ||..o{ EXAM_AUDIT : "audited by trigger"
    STUDENT ||..o{ STUDENT_AUDIT : "audited by trigger"
    STUDENT ||..o{ ACCOUNT_LOGIN : "signs up / in"
    FACULTY_ADMIN ||..o{ ACCOUNT_LOGIN : "signs in"

    ACADEMIC_YEAR {
        int year_id PK
        varchar year_code UK
        varchar year_name
        int sort_order UK
    }
    STUDENT {
        int student_id PK
        varchar student_name
        int year_id FK
        varchar email UK
        varchar username UK
        varchar password_hash
        datetime created_at
        datetime last_login_at
    }
    FACULTY_ADMIN {
        int faculty_admin_id PK
        varchar faculty_name
        varchar email UK
        varchar username UK
        varchar password_hash
        enum role
        datetime created_at
        datetime last_login_at
    }
    EXAM {
        int exam_id PK
        int created_by FK
        varchar title
        varchar subject
        datetime exam_date
        datetime deadline
        int duration_minutes
        decimal total_marks
        decimal pass_percentage
        tinyint results_released
        enum status
    }
    QUESTION {
        int question_id PK
        int created_by FK
        text question_text
        enum question_type
        json options
        decimal marks
        text correct_answer
    }
    EXAM_QUESTION {
        int exam_id PK,FK
        int question_id PK,FK
        int question_order
        decimal marks_assigned
    }
    ATTEMPT {
        int attempt_id PK
        int student_id FK
        int exam_id FK
        datetime started_at
        datetime submitted_at
        enum status
    }
    ANSWER {
        int answer_id PK
        int attempt_id FK
        int exam_id FK
        int question_id FK
        text selected_answer
        decimal marks_obtained
        datetime answered_at
    }
    RESULT {
        int result_id PK
        int attempt_id FK,UK
        decimal marks_obtained
        decimal percentage
        enum result_status
        datetime evaluated_at
    }
    EXAM_AUDIT {
        bigint audit_id PK
        int exam_id
        enum action
        varchar changed_columns
        varchar db_user
        datetime changed_at
    }
    ACCOUNT_LOGIN {
        bigint login_id PK
        enum account_type
        int account_id
        varchar username
        enum event
        varchar ip_address
        varchar user_agent
        datetime created_at
    }
    STUDENT_AUDIT {
        bigint audit_id PK
        int student_id
        enum action
        varchar changed_columns
        json old_values
        json new_values
        varchar db_user
        datetime changed_at
    }
```

### Additions to the DrawDB design (and why)

| Table | Column / rule | Reason |
|---|---|---|
| academic_year | whole table | the SE / TE / BE year of a student is data, so the year dropdown is never hard-coded |
| student | `year_id` NOT NULL, FK ON DELETE RESTRICT | every student belongs to exactly one year; a year in use cannot be deleted |
| student_audit, exam_audit | whole tables | written only by AFTER triggers: who changed what, before and after |
| account_login | whole table | every sign-in and failed sign-in (no FK: it keeps the history after an account is deleted) |
| student, faculty_admin | `last_login_at` | when the account last signed in, set by `trg_account_login_after_insert` |
| exam | `deadline`, `pass_percentage`, `results_released`, `created_at` | deadlines, PASS/FAIL rule and result release |
| question | `created_by`, `options` (JSON), `created_at` | ownership; MCQ options must be stored somewhere |
| answer | `exam_id`, `answered_at` | `exam_id` lets two composite FKs prove the question belongs to the attempt's exam |
| attempt | `UNIQUE(student_id, exam_id)` | one attempt per student per exam |
| exam_question | `UNIQUE(exam_id, question_order)` | no two questions share a position |
| answer | `UNIQUE(attempt_id, question_id)` | one answer per question per attempt |

## Integrity rules and where they live

| Rule | Enforced by |
|---|---|
| unique e-mail / username / year code | `uq_student_email`, `uq_student_username`, `uq_academic_year_code`, … |
| student name trimmed, not empty, no digits; e-mail lower-cased | `trg_student_before_insert/update` (SIGNAL 45000) |
| every change to a student recorded with old and new values | `trg_student_after_insert/update/delete` → `student_audit` |
| answer belongs to a valid attempt and to a question of that attempt's exam | `fk_answer_attempt_exam`, `fk_answer_exam_question` |
| answer `exam_id` filled from the attempt when left empty | `trg_answer_before_insert` |
| MCQ answer must be one of the question's options | `trg_answer_before_insert/update` (`JSON_CONTAINS`) |
| TRUE/FALSE answer must be TRUE or FALSE (stored upper-case) | `trg_answer_before_insert/update` |
| marks not negative and not above the marks assigned to the question | `trg_answer_before_insert/update` |
| no answers added or changed once the attempt is submitted | `trg_answer_before_insert/update` |
| a COMPLETED or CANCELLED exam cannot go back to SCHEDULED / ACTIVE | `trg_exam_before_update` |
| result percentage and PASS/FAIL always computed by the database | `trg_result_before_insert/update` (`fn_marks_percentage`, `fn_result_status`) |
| exam total marks always equal to the marks assigned | triggers on `exam_question` |
| audit of exam changes | `trg_exam_after_insert/update/delete` → `exam_audit` |
| valid durations / marks / percentages / exam window / year code | CHECK constraints (`chk_exam_duration`, `chk_academic_year_code`, …) |
| deleting a student / exam / attempt removes what belongs to it | `ON DELETE CASCADE` on attempt, exam_question, answer, result |
| a faculty member with exams or questions, a used question, a year with students stay | `NO ACTION` / `RESTRICT` foreign keys (the API names the rows that still use them) |
| a successful sign-in event belongs to an account | CHECK `chk_account_login_account` |
| last sign-in time always matches the latest successful sign-in | `trg_account_login_after_insert` |
| whole-year promotion is all-or-nothing | `sp_promote_students` (own transaction, EXIT HANDLER → ROLLBACK) |
| result creation only for fully graded, submitted attempts | `sp_finalize_attempt` |

## Views

| View | Shows |
|---|---|
| `student_year_view` | each student with year code/name, attempt count and average percentage |
| `year_summary_view` | per academic year: students, attempts, average percentage, pass rate (the summary cards) |
| `faculty_workload_view` | per faculty member: exams created, questions authored |
| `exam_overview` | each exam with author, question count and attempt counts |
| `student_result_view` | results joined with student and exam |
| `exam_performance_view` | per exam: evaluated attempts, average, pass rate |
| `sign_in_summary_view` | per account type and event: events, distinct accounts, latest time (the Sign-in log cards) |
