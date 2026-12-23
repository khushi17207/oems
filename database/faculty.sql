-- =============================================================================
-- OEMS — faculty.sql : every row of the `faculty_admin` table
--
-- This file and the table are kept in step:
--   * the dashboard rewrites this file after every insert, update or delete
--     made on Faculty & admins;
--   * to change the data here instead, edit the rows below (add, change or remove
--     lines), then press "Load file into database" under the table on the
--     dashboard, or run:   python scripts/sync_sql.py load faculty
--     Rows missing from the file are deleted, changed rows are updated, new rows
--     are inserted — all in one transaction, checked by the table's constraints
--     and triggers.
--
-- Keep the INSERT line as it is and write one row per line. Values may be SQL
-- expressions, e.g. NOW() or a (SELECT ...) look-up.
-- password_hash is a bcrypt hash. Every seeded account uses the hash of the demo
-- password Password@123; copy it for a new row, then change the password on the dashboard.
-- =============================================================================

INSERT INTO faculty_admin (faculty_admin_id, faculty_name, email, username, password_hash, role, created_at, last_login_at) VALUES
 (1, 'Neha Kulkarni', 'admin@oems.edu', 'admin', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', 'ADMIN', '2026-07-01 09:00:00', NULL),
 (2, 'Prof. Rohan Deshpande', 'rohan.d@oems.edu', 'rdeshpande', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', 'FACULTY', '2026-07-01 09:00:00', NULL),
 (3, 'Dr. Ananya Iyer', 'ananya.iyer@oems.edu', 'aiyer', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', 'FACULTY', '2026-07-01 09:00:00', NULL),
 (4, 'Prof. Sameer Kulkarni', 'sameer.k@oems.edu', 'skulkarni', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', 'FACULTY', '2026-07-01 09:00:00', NULL),
 (5, 'Dr. Pooja Menon', 'pooja.menon@oems.edu', 'pmenon', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', 'FACULTY', '2026-07-01 09:00:00', NULL);
