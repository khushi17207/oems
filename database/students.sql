-- =============================================================================
-- OEMS — students.sql : every row of the `student` table
--
-- This file and the table are kept in step:
--   * the dashboard rewrites this file after every insert, update or delete
--     made on Students;
--   * to change the data here instead, edit the rows below (add, change or remove
--     lines), then press "Load file into database" under the table on the
--     dashboard, or run:   python scripts/sync_sql.py load students
--     Rows missing from the file are deleted, changed rows are updated, new rows
--     are inserted — all in one transaction, checked by the table's constraints
--     and triggers.
--
-- Keep the INSERT line as it is and write one row per line. Values may be SQL
-- expressions, e.g. NOW() or a (SELECT ...) look-up.
-- password_hash is a bcrypt hash. Every seeded account uses the hash of the demo
-- password Password@123; copy it for a new row, then change the password on the dashboard.
-- =============================================================================

INSERT INTO student (student_id, student_name, year_id, email, username, password_hash, created_at, last_login_at) VALUES
 (1, 'Aarav Shah', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'aarav.shah@students.oems.edu', 'aarav.shah', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-07-27 09:30:00', NULL),
 (2, 'Diya Patel', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'diya.patel@students.oems.edu', 'diya.patel', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-07-29 09:30:00', NULL),
 (3, 'Vihaan Mehta', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'vihaan.mehta@students.oems.edu', 'vihaan.mehta', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-01 09:30:00', NULL),
 (4, 'Ananya Rao', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'ananya.rao@students.oems.edu', 'ananya.rao', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-06 09:30:00', NULL),
 (5, 'Ishaan Joshi', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'ishaan.joshi@students.oems.edu', 'ishaan.joshi', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-08 09:30:00', NULL),
 (6, 'Kavya Nair', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'kavya.nair@students.oems.edu', 'kavya.nair', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-11 09:30:00', NULL),
 (7, 'Arjun Reddy', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'arjun.reddy@students.oems.edu', 'arjun.reddy', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-16 09:30:00', NULL),
 (8, 'Saanvi Gupta', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'saanvi.gupta@students.oems.edu', 'saanvi.gupta', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-20 09:30:00', NULL),
 (9, 'Reyansh Kapoor', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'reyansh.kapoor@students.oems.edu', 'reyansh.kapoor', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-26 09:30:00', NULL),
 (10, 'Myra Singh', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'myra.singh@students.oems.edu', 'myra.singh', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-31 09:30:00', NULL),
 (11, 'Kabir Malhotra', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'kabir.malhotra@students.oems.edu', 'kabir.malhotra', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-10-05 09:30:00', NULL),
 (12, 'Aditi Verma', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'aditi.verma@students.oems.edu', 'aditi.verma', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-10-15 09:30:00', NULL),
 (13, 'Riya Desai', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'riya.desai@students.oems.edu', 'riya.desai', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-03 09:30:00', NULL),
 (14, 'Atharv Kulkarni', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'atharv.kulkarni@students.oems.edu', 'atharv.kulkarni', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-03 09:30:00', NULL),
 (15, 'Sara Khan', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'sara.khan@students.oems.edu', 'sara.khan', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-04 09:30:00', NULL),
 (16, 'Vivaan Iyer', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'vivaan.iyer@students.oems.edu', 'vivaan.iyer', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-04 09:30:00', NULL),
 (17, 'Anika Bose', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'anika.bose@students.oems.edu', 'anika.bose', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-05 09:30:00', NULL),
 (18, 'Rohan Pillai', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'rohan.pillai@students.oems.edu', 'rohan.pillai', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-05 09:30:00', NULL),
 (19, 'Tara Menon', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'tara.menon@students.oems.edu', 'tara.menon', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-06 09:30:00', NULL),
 (20, 'Dhruv Chopra', (SELECT year_id FROM academic_year WHERE year_code = 'FE'), 'dhruv.chopra@students.oems.edu', 'dhruv.chopra', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-06 09:30:00', NULL),
 (21, 'Ira Sharma', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'ira.sharma@students.oems.edu', 'ira.sharma', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-12 09:30:00', NULL),
 (22, 'Advik Jain', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'advik.jain@students.oems.edu', 'advik.jain', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-13 09:30:00', NULL),
 (23, 'Navya Reddy', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'navya.reddy@students.oems.edu', 'navya.reddy', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-14 09:30:00', NULL),
 (24, 'Krish Agarwal', (SELECT year_id FROM academic_year WHERE year_code = 'SE'), 'krish.agarwal@students.oems.edu', 'krish.agarwal', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-15 09:30:00', NULL),
 (25, 'Meera Joshi', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'meera.joshi@students.oems.edu', 'meera.joshi', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-17 09:30:00', NULL),
 (26, 'Ayaan Qureshi', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'ayaan.qureshi@students.oems.edu', 'ayaan.qureshi', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-18 09:30:00', NULL),
 (27, 'Pari Banerjee', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'pari.banerjee@students.oems.edu', 'pari.banerjee', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-19 09:30:00', NULL),
 (28, 'Nikhil Das', (SELECT year_id FROM academic_year WHERE year_code = 'TE'), 'nikhil.das@students.oems.edu', 'nikhil.das', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-20 09:30:00', NULL),
 (29, 'Zara Fernandes', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'zara.fernandes@students.oems.edu', 'zara.fernandes', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-21 09:30:00', NULL),
 (30, 'Aryan Thakur', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'aryan.thakur@students.oems.edu', 'aryan.thakur', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-22 09:30:00', NULL),
 (31, 'Prisha Saxena', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'prisha.saxena@students.oems.edu', 'prisha.saxena', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-23 09:30:00', NULL),
 (32, 'Yash Mittal', (SELECT year_id FROM academic_year WHERE year_code = 'BE'), 'yash.mittal@students.oems.edu', 'yash.mittal', '$2b$12$Y0N1vF34iHe.56Iv0KBHneI460mMgl./yRzW/wP3Jpd4EsS89ga0m', '2026-08-24 09:30:00', NULL);
