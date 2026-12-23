-- =============================================================================
-- OEMS — triggers.sql : automatic actions and validation rules on table events
--
-- Uses DELIMITER so the file runs unchanged in the mysql command-line client:
--   mysql -u root -p oems_db < database/triggers.sql
-- (The backend's SQL loader understands DELIMITER as well.)
--
-- A trigger runs inside the same InnoDB transaction as the statement that fired
-- it, so if that transaction rolls back, the trigger's writes roll back too.
-- SIGNAL SQLSTATE '45000' aborts the statement with MySQL error 1644 and the
-- given message; the dashboard shows that message to the user.
--
-- Contents
--   exam          : audit trail (AFTER INSERT/UPDATE/DELETE), status rules (BEFORE UPDATE)
--   exam_question : keeps exam.total_marks equal to the assigned marks
--   student       : clean-up + name rules (BEFORE), audit trail (AFTER)
--   answer        : answer validation, locking after submission, marks limits
--   result        : percentage and PASS/FAIL always recomputed by the database
-- =============================================================================

DROP TRIGGER IF EXISTS trg_exam_before_update;
DROP TRIGGER IF EXISTS trg_exam_after_insert;
DROP TRIGGER IF EXISTS trg_exam_after_update;
DROP TRIGGER IF EXISTS trg_exam_after_delete;
DROP TRIGGER IF EXISTS trg_exam_question_after_insert;
DROP TRIGGER IF EXISTS trg_exam_question_after_update;
DROP TRIGGER IF EXISTS trg_exam_question_after_delete;
DROP TRIGGER IF EXISTS trg_student_before_insert;
DROP TRIGGER IF EXISTS trg_student_before_update;
DROP TRIGGER IF EXISTS trg_student_after_insert;
DROP TRIGGER IF EXISTS trg_student_after_update;
DROP TRIGGER IF EXISTS trg_student_after_delete;
DROP TRIGGER IF EXISTS trg_answer_before_insert;
DROP TRIGGER IF EXISTS trg_answer_before_update;
DROP TRIGGER IF EXISTS trg_result_before_insert;
DROP TRIGGER IF EXISTS trg_result_before_update;

DELIMITER $$

-- =============================================================================
-- exam
-- =============================================================================

-- A finished or cancelled exam cannot be re-opened.
CREATE TRIGGER trg_exam_before_update
BEFORE UPDATE ON exam
FOR EACH ROW
BEGIN
    DECLARE v_msg VARCHAR(128);
    IF OLD.status IN ('COMPLETED', 'CANCELLED') AND NEW.status IN ('SCHEDULED', 'ACTIVE') THEN
        SET v_msg = CONCAT('Invalid status change: a ', OLD.status, ' exam cannot become ', NEW.status);
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;
END$$

-- Audit trail (exam -> exam_audit). USER() records the client account.
CREATE TRIGGER trg_exam_after_insert
AFTER INSERT ON exam
FOR EACH ROW
BEGIN
    INSERT INTO exam_audit (exam_id, action, changed_columns,
                            new_title, new_exam_date, new_duration, new_status, db_user)
    VALUES (NEW.exam_id, 'INSERT', NULL,
            NEW.title, NEW.exam_date, NEW.duration_minutes, NEW.status, USER());
END$$

CREATE TRIGGER trg_exam_after_update
AFTER UPDATE ON exam
FOR EACH ROW
BEGIN
    DECLARE v_cols VARCHAR(200) DEFAULT NULL;

    -- <=> is NULL-safe equality; total_marks is system-maintained and not audited
    IF NOT (OLD.title            <=> NEW.title)            THEN SET v_cols = CONCAT_WS(',', v_cols, 'title');            END IF;
    IF NOT (OLD.subject          <=> NEW.subject)          THEN SET v_cols = CONCAT_WS(',', v_cols, 'subject');          END IF;
    IF NOT (OLD.exam_date        <=> NEW.exam_date)        THEN SET v_cols = CONCAT_WS(',', v_cols, 'exam_date');        END IF;
    IF NOT (OLD.deadline         <=> NEW.deadline)         THEN SET v_cols = CONCAT_WS(',', v_cols, 'deadline');         END IF;
    IF NOT (OLD.duration_minutes <=> NEW.duration_minutes) THEN SET v_cols = CONCAT_WS(',', v_cols, 'duration_minutes'); END IF;
    IF NOT (OLD.pass_percentage  <=> NEW.pass_percentage)  THEN SET v_cols = CONCAT_WS(',', v_cols, 'pass_percentage');  END IF;
    IF NOT (OLD.results_released <=> NEW.results_released) THEN SET v_cols = CONCAT_WS(',', v_cols, 'results_released'); END IF;
    IF NOT (OLD.status           <=> NEW.status)           THEN SET v_cols = CONCAT_WS(',', v_cols, 'status');           END IF;

    IF v_cols IS NOT NULL THEN
        INSERT INTO exam_audit (exam_id, action, changed_columns,
                                old_title, new_title, old_exam_date, new_exam_date,
                                old_duration, new_duration, old_status, new_status, db_user)
        VALUES (NEW.exam_id, 'UPDATE', v_cols,
                OLD.title, NEW.title, OLD.exam_date, NEW.exam_date,
                OLD.duration_minutes, NEW.duration_minutes, OLD.status, NEW.status, USER());
    END IF;
END$$

CREATE TRIGGER trg_exam_after_delete
AFTER DELETE ON exam
FOR EACH ROW
BEGIN
    INSERT INTO exam_audit (exam_id, action, changed_columns,
                            old_title, old_exam_date, old_duration, old_status, db_user)
    VALUES (OLD.exam_id, 'DELETE', NULL,
            OLD.title, OLD.exam_date, OLD.duration_minutes, OLD.status, USER());
END$$

-- =============================================================================
-- exam_question: keep exam.total_marks = SUM(exam_question.marks_assigned)
-- =============================================================================
CREATE TRIGGER trg_exam_question_after_insert
AFTER INSERT ON exam_question
FOR EACH ROW
BEGIN
    UPDATE exam
       SET total_marks = (SELECT COALESCE(SUM(marks_assigned), 0)
                            FROM exam_question WHERE exam_id = NEW.exam_id)
     WHERE exam_id = NEW.exam_id;
END$$

CREATE TRIGGER trg_exam_question_after_update
AFTER UPDATE ON exam_question
FOR EACH ROW
BEGIN
    UPDATE exam
       SET total_marks = (SELECT COALESCE(SUM(marks_assigned), 0)
                            FROM exam_question WHERE exam_id = NEW.exam_id)
     WHERE exam_id = NEW.exam_id;
    IF OLD.exam_id <> NEW.exam_id THEN
        UPDATE exam
           SET total_marks = (SELECT COALESCE(SUM(marks_assigned), 0)
                                FROM exam_question WHERE exam_id = OLD.exam_id)
         WHERE exam_id = OLD.exam_id;
    END IF;
END$$

CREATE TRIGGER trg_exam_question_after_delete
AFTER DELETE ON exam_question
FOR EACH ROW
BEGIN
    UPDATE exam
       SET total_marks = (SELECT COALESCE(SUM(marks_assigned), 0)
                            FROM exam_question WHERE exam_id = OLD.exam_id)
     WHERE exam_id = OLD.exam_id;
END$$

-- =============================================================================
-- student
-- =============================================================================

-- BEFORE: tidy the values, then refuse names that are empty or contain digits.
CREATE TRIGGER trg_student_before_insert
BEFORE INSERT ON student
FOR EACH ROW
BEGIN
    SET NEW.student_name = TRIM(NEW.student_name);
    SET NEW.email        = LOWER(TRIM(NEW.email));
    IF NEW.student_name = '' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid student name: the name cannot be empty';
    END IF;
    IF REGEXP_LIKE(NEW.student_name, '[0-9]') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid student name: the name cannot contain digits';
    END IF;
END$$

CREATE TRIGGER trg_student_before_update
BEFORE UPDATE ON student
FOR EACH ROW
BEGIN
    SET NEW.student_name = TRIM(NEW.student_name);
    SET NEW.email        = LOWER(TRIM(NEW.email));
    IF NEW.student_name = '' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid student name: the name cannot be empty';
    END IF;
    IF REGEXP_LIKE(NEW.student_name, '[0-9]') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid student name: the name cannot contain digits';
    END IF;
END$$

-- AFTER: audit trail (student -> student_audit). The password hash is never copied.
CREATE TRIGGER trg_student_after_insert
AFTER INSERT ON student
FOR EACH ROW
BEGIN
    INSERT INTO student_audit (student_id, action, changed_columns, old_values, new_values, db_user)
    VALUES (NEW.student_id, 'INSERT', NULL, NULL,
            JSON_OBJECT('student_name', NEW.student_name, 'year_id', NEW.year_id,
                        'email', NEW.email, 'username', NEW.username),
            USER());
END$$

CREATE TRIGGER trg_student_after_update
AFTER UPDATE ON student
FOR EACH ROW
BEGIN
    DECLARE v_cols VARCHAR(200) DEFAULT NULL;

    IF NOT (OLD.student_name  <=> NEW.student_name)  THEN SET v_cols = CONCAT_WS(',', v_cols, 'student_name'); END IF;
    IF NOT (OLD.year_id       <=> NEW.year_id)       THEN SET v_cols = CONCAT_WS(',', v_cols, 'year_id');      END IF;
    IF NOT (OLD.email         <=> NEW.email)         THEN SET v_cols = CONCAT_WS(',', v_cols, 'email');        END IF;
    IF NOT (OLD.username      <=> NEW.username)      THEN SET v_cols = CONCAT_WS(',', v_cols, 'username');     END IF;
    IF NOT (OLD.password_hash <=> NEW.password_hash) THEN SET v_cols = CONCAT_WS(',', v_cols, 'password');     END IF;

    IF v_cols IS NOT NULL THEN
        INSERT INTO student_audit (student_id, action, changed_columns, old_values, new_values, db_user)
        VALUES (NEW.student_id, 'UPDATE', v_cols,
                JSON_OBJECT('student_name', OLD.student_name, 'year_id', OLD.year_id,
                            'email', OLD.email, 'username', OLD.username),
                JSON_OBJECT('student_name', NEW.student_name, 'year_id', NEW.year_id,
                            'email', NEW.email, 'username', NEW.username),
                USER());
    END IF;
END$$

CREATE TRIGGER trg_student_after_delete
AFTER DELETE ON student
FOR EACH ROW
BEGIN
    INSERT INTO student_audit (student_id, action, changed_columns, old_values, new_values, db_user)
    VALUES (OLD.student_id, 'DELETE', NULL,
            JSON_OBJECT('student_name', OLD.student_name, 'year_id', OLD.year_id,
                        'email', OLD.email, 'username', OLD.username),
            NULL, USER());
END$$

-- =============================================================================
-- answer: rules a CHECK constraint cannot express because they need other tables
--   1. exam_id may be left empty: it is copied from the attempt
--   2. answers can only be added/changed while the attempt is IN_PROGRESS
--      (grading — changing marks_obtained — stays allowed after submission)
--   3. an MCQ answer must be one of the question's options
--   4. a TRUE_FALSE answer must be TRUE or FALSE (stored in upper case)
--   5. marks_obtained must be between 0 and the marks assigned to the question
-- =============================================================================
CREATE TRIGGER trg_answer_before_insert
BEFORE INSERT ON answer
FOR EACH ROW
BEGIN
    DECLARE v_status  VARCHAR(20);
    DECLARE v_type    VARCHAR(20);
    DECLARE v_options JSON;
    DECLARE v_max     DECIMAL(6,2);
    DECLARE v_msg     VARCHAR(128);

    SELECT status INTO v_status FROM attempt WHERE attempt_id = NEW.attempt_id;
    IF NEW.exam_id IS NULL THEN
        SET NEW.exam_id = (SELECT exam_id FROM attempt WHERE attempt_id = NEW.attempt_id);
    END IF;

    IF v_status IS NOT NULL AND v_status <> 'IN_PROGRESS' THEN
        SET v_msg = CONCAT('Answers cannot be added: attempt ', NEW.attempt_id, ' is already ', v_status);
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    SELECT question_type, options INTO v_type, v_options FROM question WHERE question_id = NEW.question_id;
    IF NEW.selected_answer IS NOT NULL AND TRIM(NEW.selected_answer) = '' THEN
        SET NEW.selected_answer = NULL;
    END IF;
    IF NEW.selected_answer IS NOT NULL AND v_type = 'MCQ'
       AND NOT JSON_CONTAINS(v_options, JSON_QUOTE(NEW.selected_answer)) THEN
        SET v_msg = CONCAT('Invalid answer: "', LEFT(NEW.selected_answer, 40), '" is not an option of question ', NEW.question_id);
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;
    IF NEW.selected_answer IS NOT NULL AND v_type = 'TRUE_FALSE' THEN
        IF UPPER(TRIM(NEW.selected_answer)) NOT IN ('TRUE', 'FALSE') THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid answer: a true/false question accepts only TRUE or FALSE';
        END IF;
        SET NEW.selected_answer = UPPER(TRIM(NEW.selected_answer));
    END IF;

    IF NEW.marks_obtained IS NOT NULL THEN
        IF NEW.marks_obtained < 0 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid marks: marks_obtained cannot be negative';
        END IF;
        SET v_max = (SELECT marks_assigned FROM exam_question
                      WHERE exam_id = NEW.exam_id AND question_id = NEW.question_id);
        IF v_max IS NOT NULL AND NEW.marks_obtained > v_max THEN
            SET v_msg = CONCAT('Invalid marks: question ', NEW.question_id, ' is worth at most ', v_max, ' marks');
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
        END IF;
    END IF;
END$$

CREATE TRIGGER trg_answer_before_update
BEFORE UPDATE ON answer
FOR EACH ROW
BEGIN
    DECLARE v_status  VARCHAR(20);
    DECLARE v_type    VARCHAR(20);
    DECLARE v_options JSON;
    DECLARE v_max     DECIMAL(6,2);
    DECLARE v_msg     VARCHAR(128);

    IF NEW.selected_answer IS NOT NULL AND TRIM(NEW.selected_answer) = '' THEN
        SET NEW.selected_answer = NULL;
    END IF;

    IF NOT (NEW.selected_answer <=> OLD.selected_answer)
       OR NEW.attempt_id  <> OLD.attempt_id
       OR NEW.exam_id     <> OLD.exam_id
       OR NEW.question_id <> OLD.question_id THEN
        SELECT status INTO v_status FROM attempt WHERE attempt_id = OLD.attempt_id;
        IF v_status <> 'IN_PROGRESS' THEN
            SET v_msg = CONCAT('Answer is locked: attempt ', OLD.attempt_id, ' is already ', v_status);
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
        END IF;

        SELECT question_type, options INTO v_type, v_options FROM question WHERE question_id = NEW.question_id;
        IF NEW.selected_answer IS NOT NULL AND v_type = 'MCQ'
           AND NOT JSON_CONTAINS(v_options, JSON_QUOTE(NEW.selected_answer)) THEN
            SET v_msg = CONCAT('Invalid answer: "', LEFT(NEW.selected_answer, 40), '" is not an option of question ', NEW.question_id);
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
        END IF;
        IF NEW.selected_answer IS NOT NULL AND v_type = 'TRUE_FALSE' THEN
            IF UPPER(TRIM(NEW.selected_answer)) NOT IN ('TRUE', 'FALSE') THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid answer: a true/false question accepts only TRUE or FALSE';
            END IF;
            SET NEW.selected_answer = UPPER(TRIM(NEW.selected_answer));
        END IF;
    END IF;

    IF NEW.marks_obtained IS NOT NULL THEN
        IF NEW.marks_obtained < 0 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid marks: marks_obtained cannot be negative';
        END IF;
        SET v_max = (SELECT marks_assigned FROM exam_question
                      WHERE exam_id = NEW.exam_id AND question_id = NEW.question_id);
        IF v_max IS NOT NULL AND NEW.marks_obtained > v_max THEN
            SET v_msg = CONCAT('Invalid marks: question ', NEW.question_id, ' is worth at most ', v_max, ' marks');
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
        END IF;
    END IF;
END$$

-- =============================================================================
-- result: percentage and result_status are always derived from the marks,
-- the exam's total and its pass mark — whatever value the client sent.
-- =============================================================================
CREATE TRIGGER trg_result_before_insert
BEFORE INSERT ON result
FOR EACH ROW
BEGIN
    DECLARE v_total DECIMAL(7,2);
    DECLARE v_pass  DECIMAL(5,2);
    DECLARE v_msg   VARCHAR(128);

    SELECT e.total_marks, e.pass_percentage INTO v_total, v_pass
      FROM attempt a JOIN exam e ON e.exam_id = a.exam_id
     WHERE a.attempt_id = NEW.attempt_id;

    IF v_total IS NOT NULL AND NEW.marks_obtained > v_total THEN
        SET v_msg = CONCAT('Invalid result: ', NEW.marks_obtained, ' marks is more than the exam total of ', v_total);
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;
    IF v_total IS NOT NULL THEN
        SET NEW.percentage    = fn_marks_percentage(NEW.marks_obtained, v_total);
        SET NEW.result_status = fn_result_status(NEW.percentage, v_pass);
    END IF;
END$$

CREATE TRIGGER trg_result_before_update
BEFORE UPDATE ON result
FOR EACH ROW
BEGIN
    DECLARE v_total DECIMAL(7,2);
    DECLARE v_pass  DECIMAL(5,2);
    DECLARE v_msg   VARCHAR(128);

    SELECT e.total_marks, e.pass_percentage INTO v_total, v_pass
      FROM attempt a JOIN exam e ON e.exam_id = a.exam_id
     WHERE a.attempt_id = NEW.attempt_id;

    IF v_total IS NOT NULL AND NEW.marks_obtained > v_total THEN
        SET v_msg = CONCAT('Invalid result: ', NEW.marks_obtained, ' marks is more than the exam total of ', v_total);
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;
    IF v_total IS NOT NULL THEN
        SET NEW.percentage    = fn_marks_percentage(NEW.marks_obtained, v_total);
        SET NEW.result_status = fn_result_status(NEW.percentage, v_pass);
    END IF;
END$$

DELIMITER ;
