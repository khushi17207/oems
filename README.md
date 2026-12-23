# OEMS — Online Examination Management System

One **administrator dashboard** over a real MySQL exam database. The administrator signs
in, picks what to manage (students, faculty, academic years, exams, questions, attempts,
answers, results, views, audit logs, the sign-in log), filters it, and **inserts, updates and
deletes rows**. Every change goes straight to MySQL, where constraints, triggers, views and
stored procedures decide what is valid — and the students and faculty are also kept in two
**editable SQL files** (`database/students.sql`, `database/faculty.sql`) that the dashboard
rewrites after every change and that you can edit and load back.

| Layer | Technology |
|---|---|
| Frontend | React 19 + TypeScript, Vite, Tailwind CSS, React Router |
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 (Core, bound parameters), Alembic, PyMySQL, bcrypt, JWT |
| Database | MySQL 8.0.16+ (InnoDB) |
| Tests | Pytest (real MySQL), Vitest + Testing Library, Playwright end-to-end check |

Architecture, ER diagram and where each rule lives: **[docs/architecture.md](docs/architecture.md)**.

---

## 1. Project structure

```
oems/
├── .env.example                 configuration template (copy to .env)
├── database/                    the single source of truth for the schema and the data
│   ├── schema.sql               academic_year + 8 DrawDB tables + 2 audit tables, all constraints
│   ├── indexes.sql              secondary indexes
│   ├── views.sql                6 views (see section 7)
│   ├── procedures.sql           GetExamDetails, GetStudentResults, sp_exam_attempt_stats,
│   │                            sp_finalize_attempt, sp_promote_students, fn_marks_percentage, fn_result_status
│   ├── triggers.sql             16 triggers (see section 7)
│   ├── accounts.sql             account_login table, sign_in_summary_view, trg_account_login_after_insert
│   ├── seed_procedures.sql      sp_seed_exam_attempts (attempts, answers, results for the seed)
│   ├── faculty.sql              EDITABLE: every row of faculty_admin (1 admin, 4 faculty)
│   ├── students.sql             EDITABLE: every row of student (8 per year: FE, SE, TE, BE)
│   ├── seed.sql                 exams, 60 questions, exam questions, attempts, answers, results
│   ├── dml_log.sql              written by the dashboard: every statement it ran, with its values
│   └── users.sql                DCL reference for the MySQL account
├── backend/
│   ├── app/
│   │   ├── main.py              FastAPI app, middleware (request id, size limit, JSON access log)
│   │   ├── core/                settings, security, errors, logging, rate limit
│   │   ├── db/                  engine, SQL loader, initializer
│   │   ├── schemas/             Pydantic request bodies
│   │   ├── services/            registry (what may be managed), catalog (information_schema), crud,
│   │   │                        sqlfiles (students.sql / faculty.sql / dml_log.sql), accounts (sign-in)
│   │   └── api/routers/         auth, dashboard, system
│   ├── alembic/                 0001 applies database/*.sql; 0002–0004 upgrade older databases
│   ├── scripts/init_db.py       one-command database setup
│   ├── scripts/sync_sql.py      load students.sql / faculty.sql into the tables, or export them
│   ├── scripts/e2e_dashboard.py browser end-to-end check (Playwright), verified with SELECTs
│   ├── scripts/load_test.py     dependency-free load test
│   └── tests/                   90 pytest tests against MySQL
├── frontend/
│   ├── src/pages/               Login.tsx, Dashboard.tsx
│   ├── src/components/          UI kit, TopBar + dashboard/ (filters, table, form, dialogs, reports, SQL file)
│   ├── src/lib/                 API client, auth, hooks, types, form/cell helpers
│   └── src/test/                Vitest tests
└── docs/architecture.md
```

## 2. Prerequisites

* **MySQL Server 8.0.16 or newer**, running, with an administrator account (usually `root`).
* **Python 3.11+** (tested with 3.13).
* **Node.js 20+** (tested with 22).

## 3. Setup

### 3.1 Configure

```bash
cp .env.example .env            # Windows: copy .env.example .env
```

Edit `.env`: set `MYSQL_ADMIN_PASSWORD` to your MySQL root password, choose a password for
`DB_APP_PASSWORD` and set a long random `JWT_SECRET`. Nothing else needs to change.

### 3.2 Backend + database

```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/init_db.py
```

`init_db.py` performs, and prints, six steps:

1. checks the MySQL version and sets `log_bin_trust_function_creators = 1` (needed to create functions and triggers when binary logging is on);
2. creates the database `oems_db`;
3. creates the account `oems_app` with **only** SELECT, INSERT, UPDATE, DELETE, EXECUTE and CREATE TEMPORARY TABLES on it (privileges left by an older release are removed);
4. runs `alembic upgrade head` (schema, indexes, views, routines, triggers);
5. loads `faculty.sql`, `students.sql` and `seed.sql`;
6. connects as `oems_app` to verify the setup.

An existing database keeps its data; rebuild it from the SQL files with
`python scripts/init_db.py --reset` (add `--yes` to skip the prompt).

**Upgrading an existing database:** run `python scripts/init_db.py` (without `--reset`).
Migration `0004_cascade_deletes` makes deletes cascade (section 5) and drops the old
synthetic-student generator; `0003_accounts` adds `account_login`, `sign_in_summary_view`,
the sign-in trigger and `last_login_at`; `0002_dashboard` upgrades a first-release database.
Existing rows are kept — run `--reset` once to replace the old generated students with the
students in `students.sql`. The first release's accounts `oems_reader`, `oems_lab`,
`oems_lab_dcl` and the `oems_lab` database are no longer used; `database/users.sql` shows how
to drop them.

Manual alternative (MySQL client): run the files in `database/` in this order —
`schema, indexes, views, procedures, triggers, accounts, seed_procedures, faculty, students,
seed` — then the statements in `users.sql`.

### 3.3 Start

Two terminals:

```bash
# terminal 1 — API on http://127.0.0.1:8000   (Swagger UI: http://127.0.0.1:8000/docs)
cd backend
uvicorn app.main:app --reload --port 8000

# terminal 2 — web app on http://localhost:5173
cd frontend
npm install
npm run dev
```

The Vite dev server proxies `/api` to the API, so the browser talks to one origin.
Production build: `npm run build && npm run preview` (also proxies `/api`).

### 3.4 Sign in

Only **administrators** (`faculty_admin` rows with role `ADMIN`) sign in. The seeded one is
**`admin` / `Password@123`**; in development the sign-in page offers it as a demo account
(one click fills the form). Faculty members and students are data the administrator manages:
a faculty account that tries to sign in gets *"Only administrators can sign in to the
dashboard"*. Every attempt is stored in `account_login` (`SIGN_IN` or `FAILED`) and shown in
the dashboard's **Sign-in log**.

## 4. Students and faculty live in editable SQL files

`database/students.sql` and `database/faculty.sql` each hold **one INSERT with every row of
their table**. Students are 8 per academic year (FE, SE, TE, BE) with ordinary names; the
year is written as a readable look-up, for example:

```sql
INSERT INTO student (student_id, student_name, year_id, email, username, password_hash, created_at, last_login_at) VALUES
 (1, 'Aarav Shah', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'aarav.shah@students.oems.edu', ...),
 ...
```

The file and the table are **kept in step both ways**:

* **Dashboard → file.** After every insert, update, delete, bulk edit or promotion made on
  Students (or Faculty), the backend rewrites the file from the table. The statement itself,
  with its values filled in, is appended to `database/dml_log.sql`. The dashboard shows the
  file and the log under the table (**SQL file** panel), refreshed after every change.
* **File → table.** Edit the file in any editor — add a line, change values, remove a line;
  values may be SQL such as `NOW()` — then press **Load file into database** in the SQL file
  panel (or run `python scripts/sync_sql.py load students`). In one transaction, rows missing
  from the file are deleted, changed rows are updated and new rows are inserted, through the
  real table, so the constraints and triggers check every row and `student_audit` records it.
  If anything is refused, nothing changes and the error names the reason. The file is then
  rewritten in its tidy form.
* **Rebuild.** `python scripts/init_db.py --reset` creates the database again from the files.

A new row needs a `password_hash`; copy the demo hash from another row (it is the hash of
`Password@123`) and change the password on the dashboard afterwards.

## 5. Using the dashboard

```
┌ top bar: OEMS Dashboard ··························· Neha Kulkarni ADMIN · Sign out ┐
│ Manage [Students ▾]   Year [SE - Second Year ▾]                     Search [    ] │ Recent
│ Students by academic year (year_summary_view)  [FE] [SE ✓] [TE] [BE]              │ changes
│ Last operation: SQL executed ▸ · Stored row ▸ · Trigger activity ▾                 │ (audit logs
│ Students  [Add new] [Edit selected] [Bulk edit] [Delete selected (2)] [Promote]    │  and
│           [Columns] [CSV]                                                          │  sign-ins)
│ ☐ | Student id ↓ | Student name | Year | Email | Username | Created at            │
│ 32 rows · page 1 of 2            Rows per page [25 ▾]  [Previous] [Next]           │
│ SQL file students.sql   [Re-read file] [Load file into database]                   │
│   File contents ▾ · Statement log ▸                                                │
└────────────────────────────────────────────────────────────────────────────────────┘
```

* **Manage** — every table, view and audit log the registry allows, grouped. Views and audit logs (student audit, exam audit, **Sign-in log**) are read-only. Students, Faculty and the logs list the newest rows first.
* **Filters** — generated per entity: Students → *Year* dropdown (from `academic_year`); Faculty → *Role* radios (from the ENUM); Exams → *Status* radios and *Created by* dropdown; Questions → *Question type* radios; Attempts → *Exam* dropdown and *Status* radios; Answers → *Exam* dropdown; Results → *Result status* radios. Nothing is hard-coded in the frontend: every option comes from the database.
* **Summary cards** — from `year_summary_view` (students, attempts, average %, pass rate per year) or `faculty_workload_view`. Clicking a year card filters the table to that year.
* **Table** — row checkboxes, select-all, sortable columns, search, paging, page-size dropdown, column-visibility checkboxes, CSV export. Foreign keys show the referenced row's name.
* **Add new / Edit selected** (exactly one row ticked) — the form is generated from the columns: ENUM → radios, FK → dropdown, `TINYINT(1)` → checkbox, `DATETIME` → date-time input, password → write-only field (stored as a bcrypt hash). Questions get an options editor with a radio for the correct option (rules read from the CHECK constraints); answers offer the chosen question's options as radios plus *Other value…*.
* **Delete selected (N)** — the confirmation lists the rows and what is **deleted with them**: a student's attempts, answers and results; an exam's question links, attempts, answers and results (`ON DELETE CASCADE`). All rows go in one transaction. A faculty member who still owns exams or questions, a question used in an exam and an academic year that still has students are protected: the whole batch is rolled back and the message says what still uses the row (e.g. *"It is still used by 18 rows in answer, 1 row in exam_question"*).
* **Bulk edit** — one column, one value, all ticked rows, one transaction.
* **Promote** (students) — move the ticked students, or every student of one year (`CALL sp_promote_students`), to the year chosen in *Move to year*.
* **After every write** — the table, summary, SQL file panel and recent changes reload; changed rows are highlighted; a toast shows the affected rows; *Last operation* shows the SQL with its bound parameters, the stored row after the triggers and the trigger activity.
* **When MySQL refuses** — a red banner shows the trigger's / constraint's message with the MySQL error number; the form stays open and the table is unchanged.
* **URL** — entity, filters, search, sort and page live in the query string (`/?entity=students&f.year_id=2`).

## 6. Tests

```bash
cd backend && pytest                         # 90 tests, ~15 s, real MySQL
cd frontend && npm test                      # 11 tests
cd frontend && npm run typecheck && npm run lint
```

The backend suite creates **its own database** `oems_test` and writes its SQL files to a
temporary folder; it never touches `oems_db` or the files in `database/`. If MySQL is
unreachable the suite is reported as *skipped*, never as passed.

What it covers:

* **database** — CHECK / UNIQUE / FK / NOT NULL violations; cascading deletes of an exam and a student (no orphan rows) and the protected faculty / question deletes; students come from `students.sql` (5–10 per year, no generator); `year_id` required; every trigger (student name rules and audit, answer rules, exam status, result recompute, sign-in → `last_login_at`); every view against its base tables; `sp_promote_students`; COMMIT / ROLLBACK / SAVEPOINT; `oems_app` cannot run DDL or drop triggers.
* **sign-in** — admin only: wrong password, faculty account (403), student and unknown usernames refused and logged as `FAILED`; the demo account; the removed sign-up and student endpoints are gone; admin sign-ins in the Sign-in log and its summary.
* **SQL files** — a dashboard insert / update / delete rewrites `students.sql` (year written as a look-up) and appends to `dml_log.sql` (no plain passwords); `faculty.sql`; loading a hand-edited file applies one insert, one update and one delete through the triggers; a file with a non-INSERT statement or a value a trigger refuses changes nothing.
* **API** — schema read from `information_schema` (ENUM values, FK targets, CHECK-derived choice rules, cascade targets); filters, search, sort, paging; insert → update → delete for students, faculty, academic years and the whole exam chain, each confirmed with SELECT; deleting a student removes their attempts, answers and results; readable errors 1062 / 1644 / 3819 / 1452 and *"still used by …"* for protected rows; bulk delete rollback; bulk update; promotion; recent changes; **the frontend contains no hard-coded option lists or database values**.
* **frontend (Vitest)** — admin sign-in with the demo account, no sign-up or account-type switch, the 403 message; Manage and Year dropdowns from the API; the year filter request; ENUM radios; checkbox selection and select-all; the delete dialog (rows and cascade note); the MySQL error banner; the generated insert form; the SQL file panel (file, log, confirmed load).

**Browser end-to-end check** (API and Vite running, database freshly seeded):

```bash
cd backend
python -m playwright install chromium        # once
python scripts/init_db.py --reset --yes
python scripts/e2e_dashboard.py --shots ../e2e-shots
```

Confirming each step with a MySQL `SELECT`: a faculty sign-in is refused and the demo admin
signs in; a student added on the dashboard appears in `students.sql` and `dml_log.sql`; a
hand edit of `students.sql` is loaded into the table; a deleted student disappears from the
file; then Students → SE → insert → edit → invalid edit rejected by the trigger → delete →
a student with attempts deleted together with them → a protected question delete rolled
back; Faculty → role radio → insert → edit → delete; Answers → valid MCQ answer → *Other
value* rejected by the trigger → delete; whole-year promotion reflected in `students.sql`.
The check changes `students.sql`; run `git checkout database/students.sql` (or `--reset`
after restoring it) to go back to the seed.

**Results of the last run (MySQL 8.0.46, Python 3.13, Node 22):** backend 90 passed;
frontend 11 passed; end-to-end 27 checks passed; TypeScript, oxlint and ruff clean.

## 7. Database objects

**Triggers (17)**

| Trigger | Does |
|---|---|
| `trg_student_before_insert/update` | trims the name, lower-cases the e-mail; SIGNAL if the name is empty or contains digits |
| `trg_student_after_insert/update/delete` | writes `student_audit` (changed columns, old and new values as JSON, MySQL user) |
| `trg_answer_before_insert` | fills `exam_id` from the attempt; refuses answers to a submitted attempt; MCQ answer must be an option; TRUE/FALSE only (stored upper-case); marks not negative and ≤ the question's marks |
| `trg_answer_before_update` | the same checks; answer content locked once the attempt is submitted |
| `trg_exam_before_update` | a COMPLETED or CANCELLED exam cannot go back to SCHEDULED or ACTIVE |
| `trg_exam_after_insert/update/delete` | writes `exam_audit` |
| `trg_exam_question_after_insert/update/delete` | keeps `exam.total_marks` equal to the assigned marks |
| `trg_result_before_insert/update` | refuses marks above the exam total; sets `percentage` and `result_status` itself |
| `trg_account_login_after_insert` | on a successful sign-in, sets `faculty_admin.last_login_at` |

**Views (7):** `student_year_view`, `year_summary_view`, `faculty_workload_view`,
`exam_overview`, `student_result_view`, `exam_performance_view`, `sign_in_summary_view`.

**Delete rules:** `attempt → student / exam`, `exam_question → exam`, `answer → attempt /
exam_question`, `result → attempt` are `ON DELETE CASCADE`; `exam / question → faculty_admin`,
`exam_question / answer → question` and `student → academic_year` protect the parent row.

**Procedures and functions:** `sp_promote_students(IN from_code, IN to_code, OUT moved)`
(own transaction, rolls back on any error), `sp_finalize_attempt`, `sp_exam_attempt_stats`,
`GetExamDetails`, `GetStudentResults`, `fn_marks_percentage`, `fn_result_status`,
`sp_seed_exam_attempts` (seed only).

## 8. API

Interactive documentation: `http://127.0.0.1:8000/docs`. Errors always have the shape
`{"error": {"code", "message", "details": {"mysql_errno", "failed_id"?}, "request_id"}}`;
every response carries `X-Request-ID`. Every endpoint except `/api/health`,
`/api/auth/options` and `/api/auth/login` needs an administrator token.

| Method & path | Purpose |
|---|---|
| GET `/api/health` | real round trip to MySQL; 503 when unreachable |
| GET `/api/auth/options` | the demo administrator account (development only) |
| POST `/api/auth/login` `{"username", "password"}` | JWT sign-in for administrators; every attempt logged in `account_login` |
| GET `/api/auth/me` | the signed-in administrator |
| GET `/api/entities` | what can be managed |
| GET `/api/entities/{name}/schema` | columns, input types, ENUM values, FK targets, filters, CHECK-derived choice rules, `deletes_with`, `sql_file`, page sizes |
| GET `/api/entities/{name}/rows?f.<column>=…&search&sort&direction&page&page_size` | one page of rows with FK labels, plus the SELECT that produced it |
| GET `/api/entities/{name}/options?search&ids` | value/label pairs for a foreign-key dropdown |
| GET `/api/entities/{name}/distinct/{column}` | distinct values (filters on views) |
| GET `/api/entities/{name}/summary` | the entity's summary view |
| POST `/api/entities/{name}/rows` `{"values": {…}}` | insert one row |
| PUT `/api/entities/{name}/rows/{id}` `{"values": {…}}` | update one row (composite keys as `exam_id:question_id`) |
| DELETE `/api/entities/{name}/rows` `{"ids": […]}` | delete many rows in one transaction (dependants cascade) |
| POST `/api/entities/{name}/bulk-update` `{"ids", "column", "value"}` | one column, many rows, one transaction |
| GET `/api/lookups/academic-years` | the years, in `sort_order` |
| POST `/api/students/promote` `{"to_year_id", "ids"}` or `{"to_year_id", "from_year_id"}` | move ticked students / a whole year |
| GET `/api/sql-files/{name}` | `students.sql` / `faculty.sql`: path, contents, last write, tail of `dml_log.sql` |
| POST `/api/sql-files/{name}/load` | apply the edited file to the table (inserted / updated / deleted counts) |
| GET `/api/recent-changes?limit` | latest `student_audit`, `exam_audit` and `account_login` rows |

Every write returns `affected_rows`, `changed_ids`, `statements` (SQL + bound parameters,
passwords masked), `stored_rows`, `audit_rows` (+ `audit_total`) and `trigger_effects`.

Testing with Postman: `POST /api/auth/login` with
`{"username":"admin","password":"Password@123"}`, copy `access_token` and send it as
`Authorization: Bearer <token>`. Postman can also import `http://127.0.0.1:8000/openapi.json`.

## 9. Security model

* Passwords are bcrypt hashes; authentication uses signed JWTs (HS256) with expiry; only administrator accounts receive a token.
* Sign-in is rate-limited; a wrong password and an unknown username give the same answer and take about the same time; every attempt is logged.
* The API connects only as `oems_app` (DML, EXECUTE and session-only temporary tables; no DDL), so it cannot drop or bypass a constraint, trigger or view. The administrator account is used only by `init_db.py` and the tests.
* Table names come only from the registry and column names only from `information_schema`; both are back-quoted. Every value is a bound parameter. Password values are masked in the SQL shown in the UI.
* Loading a SQL file accepts only `INSERT INTO <that table>` statements; the rows are staged in a temporary table and applied through the real table, so every constraint and trigger applies.
* Request bodies are size-limited and database error text is sanitised before it is returned.

## 10. Load test

With the API running: `python scripts/load_test.py --users 10 --duration 20` (no extra
dependencies). It prints throughput and p50 / p95 / p99 per dashboard endpoint.

## 11. Known limitations

* Rate limiting and the SQL-file writer are in-process (single-worker deployment assumed).
* The SQL files are written on the machine that runs the API, into its `database/` folder (`SQL_FILES_DIR` changes the folder).
* `init_db.py` sets `log_bin_trust_function_creators = 1` globally on the server (a common local-development setting).
* Dates are MySQL `DATETIME` values in the server's local time; run browser, API and MySQL in the same time zone.
* Google Fonts are loaded from the internet; offline, the UI falls back to system fonts.

## 12. Troubleshooting

| Symptom | Fix |
|---|---|
| `init_db.py`: cannot connect as administrator | check `MYSQL_ADMIN_USER/PASSWORD`, `DB_HOST`, that MySQL is running (`services.msc` → MySQL80 on Windows) |
| `[6/6]` reports `Access denied` | set `DB_ACCOUNT_HOST=%` in `.env` and rerun `python scripts/init_db.py` |
| `Authentication plugin 'caching_sha2_password' requires cryptography` | `pip install -r requirements.txt` inside the venv |
| Frontend shows "The API server is not reachable" | start uvicorn on port 8000 (or set `VITE_API_TARGET`) |
| "Only administrators can sign in" | use an account whose role is `ADMIN` (seed: `admin`) |
| Loading `students.sql` says *Access denied … to database* | the API account lacks CREATE TEMPORARY TABLES: rerun `python scripts/init_db.py` |
| Loading `students.sql` is refused | read the message: it names the line (only `INSERT INTO student` allowed) or the rule MySQL applied; nothing was changed |
| A delete says *"still used by …"* | that faculty member / question / year is still referenced; delete or change those rows first |
| Port already in use | `uvicorn … --port 8001` and `VITE_API_TARGET=http://127.0.0.1:8001 npm run dev` |
