# Online Examination Management System (OEMS)

OEMS is an Online Examination Management System designed to organize examination-related activities, including student and faculty/admin accounts, exam creation and scheduling, question-bank management, student attempts, answer submission, and result storage.

## Project Overview

The project uses a relational MySQL database. The database schema defines primary keys, foreign keys, unique constraints, check constraints, and audit tables to help maintain data integrity and record important changes.

## Entity Relationship Diagram

The following diagram represents the main operational entities and their relationships in the OEMS database.

![OEMS Entity Relationship Diagram](docs/images/oems-er-diagram.png)

**Note:** The diagram shows the main operational tables. The database schema also contains two audit tables, `exam_audit` and `student_audit`, which are not displayed in this diagram. The SQL file `database/schema.sql` is the authoritative reference for all tables, columns, keys, and constraints.

## Main Features

- Student account and profile management.
- Faculty and administrator account management.
- Examination creation and scheduling.
- Reusable question-bank management.
- Assignment of questions to examinations.
- Recording of student examination attempts.
- Storage of submitted answers.
- Evaluation and storage of examination results.
- Audit history for examination and student record changes.

## Database Design

The database contains the following tables:

| Table | Purpose |
|---|---|
| `academic_year` | Stores academic-year categories such as FE, SE, TE, and BE. |
| `student` | Stores student details, login information, and academic-year reference. |
| `faculty_admin` | Stores faculty and administrator accounts; the `role` column distinguishes the roles. |
| `exam` | Stores exam details, creator, schedule, duration, marks, release settings, and status. |
| `question` | Stores reusable questions, question type, options, marks, answer key, and creator. |
| `exam_question` | Maps questions to exams and stores question order and marks assigned. |
| `attempt` | Stores a student's attempt for an exam, including start time, submission time, and status. |
| `answer` | Stores the response to a question in an attempt and the marks obtained, if evaluated. |
| `result` | Stores the evaluated marks, percentage, and PASS/FAIL status for an attempt. |
| `exam_audit` | Stores changes made to examination records. |
| `student_audit` | Stores changes made to student records. |

### Key Relationships

- One academic year can be associated with many students. Each student references one academic year.
- One faculty/admin account can create multiple exams and multiple questions.
- Exams and questions have a many-to-many relationship through `exam_question`.
- One student can have multiple attempts across different exams. The current schema enforces at most one attempt for each student-exam pair through a unique constraint on `(student_id, exam_id)`.
- Each attempt belongs to one student and one exam.
- One attempt can contain multiple answers.
- Each answer is linked to a question assigned to the same exam as the attempt. The schema enforces this using foreign-key constraints.
- Each attempt can have at most one result because `result.attempt_id` is unique.
- The audit tables intentionally do not have foreign keys to the records they audit, allowing audit history to remain even if an audited record is deleted.

## Technology Stack

- **Database:** MySQL 8.0.16+
- **Storage Engine:** InnoDB
- **Backend:** Python with FastAPI
- **Frontend:** React, TypeScript, and Vite

## Database Setup

### Requirements

- MySQL Server 8.0.16 or later.
- Access to the project files.

### Create the Database

Open MySQL and create the database:

```sql
CREATE DATABASE oems_db;
```

### Run the Schema

From the project root, run:

```bash
mysql -u root -p oems_db < database/schema.sql
```

Run `schema.sql` against an empty `oems_db` database. This script creates the database tables and inserts the initial academic-year lookup records.

Other SQL files in the `database/` directory provide additional database objects, sample data, or setup operations. Run them according to their dependencies and the instructions in the respective scripts.

## Repository Structure

```text
oems/
├── database/
│   ├── schema.sql
│   ├── indexes.sql
│   ├── views.sql
│   ├── procedures.sql
│   ├── triggers.sql
│   └── seed.sql
├── backend/
├── frontend/
├── docs/
│   └── images/
│       └── oems-er-diagram.png
├── .env.example
└── README.md
```

The structure above highlights the main project directories and database scripts. The backend and frontend directories may contain additional application files.

## Security

- Passwords should be stored as password hashes, not plaintext.
- Do not commit database passwords, JWT secrets, API keys, or other credentials.
- Do not commit real student information or confidential examination data.
