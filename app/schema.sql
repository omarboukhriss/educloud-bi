-- EduCloud BI relational schema (SQLite and PostgreSQL).
-- Tenant rule: every school-owned table has school_id, and cross-table references use
-- composite foreign keys (school_id, x_id) so a row can never point into another school.

CREATE TABLE IF NOT EXISTS schools (
  id {PK}, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE, address TEXT, city TEXT, phone TEXT, email TEXT, logo TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  data_version INTEGER NOT NULL DEFAULT 1, show_rank INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS roles (code TEXT PRIMARY KEY, name TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS users (
  id {PK}, school_id INTEGER REFERENCES schools(id), role TEXT NOT NULL REFERENCES roles(code),
  email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, full_name TEXT NOT NULL, phone TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  last_login_at TEXT, created_at TEXT NOT NULL,
  UNIQUE (school_id, id), CHECK (role = 'super_admin' OR school_id IS NOT NULL));

CREATE TABLE IF NOT EXISTS sessions (
  id {PK}, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL, created_at TEXT NOT NULL, ip TEXT);

CREATE TABLE IF NOT EXISTS password_resets (
  id {PK}, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL, used_at TEXT);

CREATE TABLE IF NOT EXISTS login_attempts (id {PK}, key TEXT NOT NULL, attempted_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS academic_years (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL,
  start_date TEXT NOT NULL, end_date TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 0,
  closed_terms INTEGER NOT NULL DEFAULT 0,
  UNIQUE (school_id, name), UNIQUE (school_id, id));

CREATE TABLE IF NOT EXISTS parents (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), user_id INTEGER UNIQUE,
  first_name TEXT NOT NULL, last_name TEXT NOT NULL, email TEXT, phone TEXT, address TEXT, occupation TEXT,
  UNIQUE (school_id, id),
  FOREIGN KEY (school_id, user_id) REFERENCES users(school_id, id));

CREATE TABLE IF NOT EXISTS teachers (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), user_id INTEGER UNIQUE,
  first_name TEXT NOT NULL, last_name TEXT NOT NULL, email TEXT, phone TEXT, hire_date TEXT,
  target_hours {NUM} NOT NULL DEFAULT 18,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  UNIQUE (school_id, id),
  FOREIGN KEY (school_id, user_id) REFERENCES users(school_id, id));

CREATE TABLE IF NOT EXISTS rooms (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL,
  capacity INTEGER NOT NULL CHECK (capacity > 0), kind TEXT NOT NULL DEFAULT 'classroom',
  UNIQUE (school_id, name), UNIQUE (school_id, id));

CREATE TABLE IF NOT EXISTS classes (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL, level TEXT NOT NULL,
  capacity INTEGER NOT NULL CHECK (capacity > 0), room_id INTEGER, homeroom_teacher_id INTEGER,
  UNIQUE (school_id, name), UNIQUE (school_id, id),
  FOREIGN KEY (school_id, room_id) REFERENCES rooms(school_id, id),
  FOREIGN KEY (school_id, homeroom_teacher_id) REFERENCES teachers(school_id, id));

CREATE TABLE IF NOT EXISTS subjects (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL, code TEXT NOT NULL,
  coefficient {NUM} NOT NULL DEFAULT 1 CHECK (coefficient > 0),
  UNIQUE (school_id, code), UNIQUE (school_id, id));

CREATE TABLE IF NOT EXISTS teacher_subjects (
  school_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, subject_id INTEGER NOT NULL,
  PRIMARY KEY (teacher_id, subject_id),
  FOREIGN KEY (school_id, teacher_id) REFERENCES teachers(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, subject_id) REFERENCES subjects(school_id, id) ON DELETE CASCADE);

CREATE TABLE IF NOT EXISTS class_subjects (
  id {PK}, school_id INTEGER NOT NULL, class_id INTEGER NOT NULL, subject_id INTEGER NOT NULL,
  weekly_hours {NUM} NOT NULL DEFAULT 2 CHECK (weekly_hours > 0),
  UNIQUE (class_id, subject_id),
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, subject_id) REFERENCES subjects(school_id, id) ON DELETE CASCADE);

CREATE TABLE IF NOT EXISTS students (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), user_id INTEGER UNIQUE,
  class_id INTEGER, parent_id INTEGER, first_name TEXT NOT NULL, last_name TEXT NOT NULL,
  date_of_birth TEXT NOT NULL, gender TEXT NOT NULL CHECK (gender IN ('F','M')), address TEXT, city TEXT,
  enrollment_date TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive','withdrawn','graduated')),
  UNIQUE (school_id, id),
  FOREIGN KEY (school_id, user_id) REFERENCES users(school_id, id),
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id),
  FOREIGN KEY (school_id, parent_id) REFERENCES parents(school_id, id));

CREATE TABLE IF NOT EXISTS enrollments (
  id {PK}, school_id INTEGER NOT NULL, student_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
  academic_year_id INTEGER NOT NULL, enrolled_on TEXT NOT NULL, withdrawn_on TEXT,
  UNIQUE (student_id, academic_year_id),
  FOREIGN KEY (school_id, student_id) REFERENCES students(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS teacher_assignments (
  id {PK}, school_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
  subject_id INTEGER NOT NULL, academic_year_id INTEGER NOT NULL,
  UNIQUE (class_id, subject_id, academic_year_id),
  FOREIGN KEY (school_id, teacher_id) REFERENCES teachers(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, subject_id) REFERENCES subjects(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS teacher_absences (
  id {PK}, school_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, date TEXT NOT NULL, reason TEXT,
  replacement_teacher_id INTEGER,
  UNIQUE (teacher_id, date),
  FOREIGN KEY (school_id, teacher_id) REFERENCES teachers(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, replacement_teacher_id) REFERENCES teachers(school_id, id));

CREATE TABLE IF NOT EXISTS timetables (
  id {PK}, school_id INTEGER NOT NULL, academic_year_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
  subject_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, room_id INTEGER NOT NULL,
  day INTEGER NOT NULL CHECK (day BETWEEN 1 AND 6), start_time TEXT NOT NULL, end_time TEXT NOT NULL,
  CHECK (start_time < end_time),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id),
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, subject_id) REFERENCES subjects(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, teacher_id) REFERENCES teachers(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, room_id) REFERENCES rooms(school_id, id));

CREATE TABLE IF NOT EXISTS attendance (
  id {PK}, school_id INTEGER NOT NULL, student_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
  academic_year_id INTEGER NOT NULL, date TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('present','absent','late','excused')), note TEXT, recorded_by INTEGER,
  UNIQUE (student_id, date),
  FOREIGN KEY (school_id, student_id) REFERENCES students(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id),
  FOREIGN KEY (school_id, recorded_by) REFERENCES users(school_id, id));

CREATE TABLE IF NOT EXISTS evaluations (
  id {PK}, school_id INTEGER NOT NULL, academic_year_id INTEGER NOT NULL, term INTEGER NOT NULL CHECK (term BETWEEN 1 AND 3),
  class_id INTEGER NOT NULL, subject_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, title TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'test', date TEXT NOT NULL, coefficient {NUM} NOT NULL DEFAULT 1 CHECK (coefficient > 0),
  locked INTEGER NOT NULL DEFAULT 0,
  UNIQUE (school_id, id),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id),
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id),
  FOREIGN KEY (school_id, subject_id) REFERENCES subjects(school_id, id),
  FOREIGN KEY (school_id, teacher_id) REFERENCES teachers(school_id, id));

CREATE TABLE IF NOT EXISTS grades (
  id {PK}, school_id INTEGER NOT NULL, evaluation_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
  score {NUM} NOT NULL CHECK (score >= 0 AND score <= 20), comment TEXT, updated_at TEXT NOT NULL,
  UNIQUE (evaluation_id, student_id),
  FOREIGN KEY (school_id, evaluation_id) REFERENCES evaluations(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, student_id) REFERENCES students(school_id, id) ON DELETE CASCADE);

CREATE TABLE IF NOT EXISTS report_cards (
  id {PK}, school_id INTEGER NOT NULL, student_id INTEGER NOT NULL, academic_year_id INTEGER NOT NULL,
  term INTEGER NOT NULL CHECK (term BETWEEN 1 AND 3), general_comment TEXT, subject_comments TEXT,
  published INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
  UNIQUE (student_id, academic_year_id, term),
  FOREIGN KEY (school_id, student_id) REFERENCES students(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS fees (
  id {PK}, school_id INTEGER NOT NULL, academic_year_id INTEGER NOT NULL, name TEXT NOT NULL,
  level TEXT, amount {NUM} NOT NULL CHECK (amount > 0), due_date TEXT NOT NULL,
  UNIQUE (school_id, id),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS invoices (
  id {PK}, school_id INTEGER NOT NULL, fee_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
  academic_year_id INTEGER NOT NULL, number TEXT NOT NULL, amount {NUM} NOT NULL CHECK (amount > 0),
  issued_on TEXT NOT NULL, due_date TEXT NOT NULL,
  UNIQUE (school_id, number), UNIQUE (fee_id, student_id), UNIQUE (school_id, id),
  FOREIGN KEY (school_id, fee_id) REFERENCES fees(school_id, id),
  FOREIGN KEY (school_id, student_id) REFERENCES students(school_id, id),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS payments (
  id {PK}, school_id INTEGER NOT NULL, invoice_id INTEGER NOT NULL, amount {NUM} NOT NULL CHECK (amount > 0),
  paid_on TEXT NOT NULL, method TEXT NOT NULL, reference TEXT, recorded_by INTEGER,
  FOREIGN KEY (school_id, invoice_id) REFERENCES invoices(school_id, id),
  FOREIGN KEY (school_id, recorded_by) REFERENCES users(school_id, id));

CREATE TABLE IF NOT EXISTS messages (
  id {PK}, school_id INTEGER NOT NULL, sender_id INTEGER NOT NULL, recipient_id INTEGER NOT NULL,
  kind TEXT NOT NULL DEFAULT 'message' CHECK (kind IN ('message','request','complaint')),
  subject TEXT NOT NULL, body TEXT NOT NULL, reply_to INTEGER, resolved INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, read_at TEXT,
  FOREIGN KEY (school_id, sender_id) REFERENCES users(school_id, id),
  FOREIGN KEY (school_id, recipient_id) REFERENCES users(school_id, id));

CREATE TABLE IF NOT EXISTS announcements (
  id {PK}, school_id INTEGER NOT NULL, author_id INTEGER, title TEXT NOT NULL, body TEXT NOT NULL,
  audience TEXT NOT NULL CHECK (audience IN ('all','parents','students','teachers')), class_id INTEGER,
  created_at TEXT NOT NULL,
  UNIQUE (school_id, id),
  FOREIGN KEY (school_id, author_id) REFERENCES users(school_id, id),
  FOREIGN KEY (school_id, class_id) REFERENCES classes(school_id, id));

CREATE TABLE IF NOT EXISTS announcement_reads (
  school_id INTEGER NOT NULL, announcement_id INTEGER NOT NULL, user_id INTEGER NOT NULL, read_at TEXT NOT NULL,
  PRIMARY KEY (announcement_id, user_id),
  FOREIGN KEY (school_id, announcement_id) REFERENCES announcements(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, user_id) REFERENCES users(school_id, id) ON DELETE CASCADE);

CREATE TABLE IF NOT EXISTS notifications (
  id {PK}, school_id INTEGER, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL, title TEXT NOT NULL, body TEXT, link TEXT, dedupe_key TEXT,
  created_at TEXT NOT NULL, read_at TEXT,
  UNIQUE (user_id, dedupe_key));

CREATE TABLE IF NOT EXISTS risk_scores (
  id {PK}, school_id INTEGER NOT NULL, student_id INTEGER NOT NULL, academic_year_id INTEGER NOT NULL,
  score INTEGER NOT NULL, level TEXT NOT NULL, details TEXT NOT NULL, computed_at TEXT NOT NULL,
  UNIQUE (student_id, academic_year_id),
  FOREIGN KEY (school_id, student_id) REFERENCES students(school_id, id) ON DELETE CASCADE,
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS analytics_snapshots (
  id {PK}, school_id INTEGER NOT NULL REFERENCES schools(id), academic_year_id INTEGER NOT NULL,
  snapshot_date TEXT NOT NULL, metric TEXT NOT NULL, value {NUM},
  UNIQUE (school_id, academic_year_id, snapshot_date, metric),
  FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years(school_id, id));

CREATE TABLE IF NOT EXISTS audit_logs (
  id {PK}, school_id INTEGER REFERENCES schools(id), user_id INTEGER REFERENCES users(id), user_name TEXT,
  role TEXT, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER, details TEXT, ip TEXT, created_at TEXT NOT NULL);

CREATE INDEX IF NOT EXISTS ix_users_school ON users (school_id, role);
CREATE INDEX IF NOT EXISTS ix_students_school ON students (school_id, status, last_name);
CREATE INDEX IF NOT EXISTS ix_students_class ON students (class_id);
CREATE INDEX IF NOT EXISTS ix_students_parent ON students (parent_id);
CREATE INDEX IF NOT EXISTS ix_enroll_year ON enrollments (school_id, academic_year_id, class_id);
CREATE INDEX IF NOT EXISTS ix_assign_teacher ON teacher_assignments (teacher_id, academic_year_id);
CREATE INDEX IF NOT EXISTS ix_tt_year ON timetables (school_id, academic_year_id, day);
CREATE INDEX IF NOT EXISTS ix_att_year ON attendance (school_id, academic_year_id, date);
CREATE INDEX IF NOT EXISTS ix_att_class ON attendance (class_id, date);
CREATE INDEX IF NOT EXISTS ix_eval_year ON evaluations (school_id, academic_year_id, term, class_id);
CREATE INDEX IF NOT EXISTS ix_grades_student ON grades (student_id);
CREATE INDEX IF NOT EXISTS ix_invoices_year ON invoices (school_id, academic_year_id, due_date);
CREATE INDEX IF NOT EXISTS ix_invoices_student ON invoices (student_id);
CREATE INDEX IF NOT EXISTS ix_payments_invoice ON payments (invoice_id);
CREATE INDEX IF NOT EXISTS ix_messages_recipient ON messages (recipient_id, read_at);
CREATE INDEX IF NOT EXISTS ix_messages_school ON messages (school_id, created_at);
CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications (user_id, read_at);
CREATE INDEX IF NOT EXISTS ix_audit_school ON audit_logs (school_id, created_at);
CREATE INDEX IF NOT EXISTS ix_login_attempts ON login_attempts (key, attempted_at)
