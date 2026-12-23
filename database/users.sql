-- =============================================================================
-- OEMS — users.sql : DCL reference for the MySQL account used by the API
--
-- scripts/init_db.py runs exactly these statements (with the password from
-- .env). Replace the <...> placeholder before running it as an administrator.
-- Use '%' instead of 'localhost' if your MySQL only matches TCP clients by IP.
-- =============================================================================

-- Application account: reads and writes data and runs the stored routines.
-- It cannot create, alter or drop tables, and has no rights on other databases.
CREATE USER IF NOT EXISTS 'oems_app'@'localhost' IDENTIFIED BY '<app password>';
GRANT SELECT, INSERT, UPDATE, DELETE, EXECUTE, CREATE TEMPORARY TABLES ON oems_db.* TO 'oems_app'@'localhost';
-- CREATE TEMPORARY TABLES: loading students.sql / faculty.sql stages the rows in a session-only table.

-- Verify
SHOW GRANTS FOR 'oems_app'@'localhost';

-- The first release also created oems_reader, oems_lab, oems_lab_dcl and the
-- oems_lab database for its SQL lab. The dashboard does not use them; remove
-- them if they exist:
--   DROP USER IF EXISTS 'oems_reader'@'localhost', 'oems_lab'@'localhost', 'oems_lab_dcl'@'localhost';
--   DROP DATABASE IF EXISTS oems_lab;
