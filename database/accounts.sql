-- =============================================================================
-- OEMS — accounts.sql : sign-in history
--
-- Every sign-in attempt the API handles is stored here (only administrators
-- sign in to the dashboard):
--   SIGN_IN   an administrator signed in
--   FAILED    a wrong password, an unknown username, or an account that is not
--             an administrator
--   REGISTER  kept for rows written by the earlier release that had student sign-up
-- trg_account_login_after_insert then copies the time of a REGISTER / SIGN_IN
-- into student.last_login_at or faculty_admin.last_login_at, so the Students
-- and Faculty tables show when each account last signed in.
--
-- The file is idempotent (IF NOT EXISTS / DROP ... IF EXISTS / OR REPLACE), so
-- migrations can re-apply it. Uses DELIMITER for the trigger body.
-- =============================================================================

CREATE TABLE IF NOT EXISTS account_login (
    login_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    account_type  ENUM('STUDENT','STAFF')            NOT NULL,
    account_id    INT UNSIGNED                       NULL,   -- NULL when the username matched no account
    username      VARCHAR(255)                       NOT NULL,   -- as typed: username or e-mail
    event         ENUM('REGISTER','SIGN_IN','FAILED') NOT NULL,
    ip_address    VARCHAR(45)                        NULL,
    user_agent    VARCHAR(255)                       NULL,
    created_at    DATETIME(3)                        NOT NULL DEFAULT CURRENT_TIMESTAMP(3),

    CONSTRAINT pk_account_login PRIMARY KEY (login_id),
    -- a successful event always belongs to an account
    CONSTRAINT chk_account_login_account CHECK (event = 'FAILED' OR account_id IS NOT NULL),
    INDEX idx_account_login_time (created_at),
    INDEX idx_account_login_account (account_type, account_id, created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- Per account type and event: how many, and when the latest one happened.
CREATE OR REPLACE VIEW sign_in_summary_view AS
SELECT
    account_type,
    event,
    COUNT(*)                         AS events,
    COUNT(DISTINCT account_id)       AS accounts,
    MAX(created_at)                  AS last_event_at
FROM account_login
GROUP BY account_type, event;

DROP TRIGGER IF EXISTS trg_account_login_after_insert;

DELIMITER $$

CREATE TRIGGER trg_account_login_after_insert
AFTER INSERT ON account_login
FOR EACH ROW
BEGIN
    IF NEW.event IN ('REGISTER', 'SIGN_IN') THEN
        IF NEW.account_type = 'STUDENT' THEN
            UPDATE student SET last_login_at = NEW.created_at WHERE student_id = NEW.account_id;
        ELSE
            UPDATE faculty_admin SET last_login_at = NEW.created_at WHERE faculty_admin_id = NEW.account_id;
        END IF;
    END IF;
END$$

DELIMITER ;
