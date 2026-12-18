"""ResumeIQ SQLite storage."""
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / 'database' / 'resumeiq.db'
INTERVIEW_STATUSES = ('Requested', 'Scheduled', 'Completed', 'Needs follow-up', 'Cancelled')


def connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    con.execute('PRAGMA busy_timeout = 15000')
    return con


@contextmanager
def transaction():
    with closing(connect()) as connection, connection:
        yield connection


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with transaction() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS jobs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL,
          department TEXT NOT NULL,
          description TEXT NOT NULL,
          requirements TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open','Closed')),
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS applications (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          job_id INTEGER NOT NULL REFERENCES jobs(id),
          applicant_name TEXT NOT NULL,
          email TEXT NOT NULL,
          resume_filename TEXT NOT NULL,
          resume_path TEXT NOT NULL,
          resume_text TEXT NOT NULL,
          hr_status TEXT NOT NULL DEFAULT 'Submitted' CHECK (
            hr_status IN ('Submitted','Under Review','Interview Invited','Shortlisted','Not Selected')
          ),
          ai_status TEXT NOT NULL DEFAULT 'Not screened',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(job_id,email)
        );
        CREATE TABLE IF NOT EXISTS interviews (
          application_id INTEGER PRIMARY KEY REFERENCES applications(id),
          status TEXT NOT NULL CHECK (
            status IN ('Requested','Scheduled','Completed','Needs follow-up','Cancelled')
          ),
          scheduled_at TEXT,
          instructions TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS ai_screenings (
          application_id INTEGER PRIMARY KEY REFERENCES applications(id),
          model_id TEXT NOT NULL,
          model_version TEXT NOT NULL,
          status TEXT NOT NULL CHECK (status IN ('Screened', 'Screening failed')),
          fit_label TEXT CHECK (fit_label IN ('Good Fit', 'Potential Fit', 'No Fit')),
          error_details TEXT,
          screened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          CHECK ((status = 'Screened' AND fit_label IS NOT NULL AND error_details IS NULL)
              OR (status = 'Screening failed' AND fit_label IS NULL AND error_details IS NOT NULL))
        );
        ''')
        n = c.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
        if not n:
            c.executemany('INSERT INTO jobs(title,department,description,requirements) VALUES (?,?,?,?)', [
                ('Junior Web Developer','Engineering',
                 'Support the development of responsive web applications and maintain backend services.',
                 'HTML, CSS, JavaScript, PHP, Laravel, SQL, Git'),
                ('Data Analyst','Analytics',
                 'Prepare reports, analyze datasets, and communicate evidence-based findings.',
                 'Python, SQL, spreadsheets, data visualization'),
                ('UI/UX Designer','Design',
                 'Create wireframes and prototypes for usable digital interfaces.',
                 'Figma, usability testing, wireframing, prototyping'),
            ])


def open_jobs():
    with transaction() as c:
        return [dict(r) for r in c.execute('SELECT * FROM jobs WHERE status="Open" ORDER BY id DESC')]


def all_jobs():
    with transaction() as c:
        return [dict(r) for r in c.execute('SELECT * FROM jobs ORDER BY id DESC')]


def get_job(job_id):
    with transaction() as c:
        row = c.execute('SELECT * FROM jobs WHERE id=?', (int(job_id),)).fetchone()
        return dict(row) if row else None


def add_job(title, department, description, requirements):
    if not all((x or '').strip() for x in (title, department, description, requirements)):
        raise ValueError('Complete all job fields before saving.')
    with transaction() as c:
        cur = c.execute('INSERT INTO jobs(title,department,description,requirements) VALUES(?,?,?,?)',
                        (title.strip(),department.strip(),description.strip(),requirements.strip()))
        return cur.lastrowid


def create_application(job_id, name, email, stored_name, stored_path, resume_text):
    name, email = name.strip(), email.strip().lower()
    if not name or not email or '@' not in email:
        raise ValueError('Enter a name and valid email address.')
    if not resume_text.strip():
        raise ValueError('Could not extract text from this resume. Please use a text-based PDF or DOCX.')
    with transaction() as c:
        job = c.execute('SELECT status FROM jobs WHERE id=?', (int(job_id),)).fetchone()
        if not job or job['status'] != 'Open':
            raise ValueError('This job is no longer available.')
        try:
            cur = c.execute('''INSERT INTO applications
                (job_id,applicant_name,email,resume_filename,resume_path,resume_text)
                VALUES(?,?,?,?,?,?)''', (int(job_id),name,email,stored_name,str(stored_path),resume_text))
        except sqlite3.IntegrityError as exc:
            raise ValueError('This email has already applied for that job.') from exc
        return cur.lastrowid


def applications(email=None):
    sql='''SELECT a.id, a.applicant_name, a.email, a.hr_status, a.ai_status,
                  a.created_at, a.resume_filename, a.resume_text, a.resume_path,
                  s.status AS screening_status,
                  j.id AS job_id,j.title AS job_title,j.description,j.requirements
           FROM applications a JOIN jobs j ON a.job_id=j.id
           LEFT JOIN ai_screenings s ON s.application_id=a.id'''
    args=()
    if email:
        sql += ' WHERE a.email=?'
        args=(email.strip().lower(),)
    sql += ' ORDER BY a.id DESC'
    with transaction() as c:
        return [dict(r) for r in c.execute(sql,args)]


def applicant_page(query, job, label, status, page, size=10):
    """Count and fetch one filtered page from the same SQLite snapshot."""
    source = """ FROM applications a JOIN jobs j ON j.id = a.job_id
                 LEFT JOIN ai_screenings s ON s.application_id = a.id"""
    clauses, args = [], []
    for field, value in (("a.job_id", job), ("a.hr_status", status),
                         ("COALESCE(s.fit_label, s.status, 'Not screened')", label)):
        if value:
            clauses.append(field + " = ?")
            args.append(value)
    term = (query or "").strip().casefold()
    if term:
        clauses.append("""instr(casefold(a.applicant_name || ' ' || a.email || ' ' ||
                        j.title || printf(' APP-%04d #%d', a.id, a.id)), ?) > 0""")
        args.append(term)
    if clauses:
        source += " WHERE " + " AND ".join(clauses)
    with transaction() as c:
        c.create_function("casefold", 1, str.casefold)
        c.execute("BEGIN")
        total = c.execute("SELECT COUNT(*)" + source, args).fetchone()[0]
        pages = max(1, (total + size - 1) // size)
        page = max(1, min(int(page or 1), pages))
        offset = (page - 1) * size
        sql = """SELECT a.id, a.applicant_name, j.title AS job_title, a.hr_status,
                        s.fit_label AS ai_status, s.status AS screening_status""" + source
        rows = c.execute(sql + " ORDER BY a.id DESC LIMIT ? OFFSET ?", [*args, size, offset])
        return [dict(row) for row in rows], total, page, pages, offset


def update_hr_status(application_id, status):
    statuses={'Submitted','Under Review','Interview Invited','Shortlisted','Not Selected'}
    if status not in statuses:
        raise ValueError('Invalid HR status.')
    with transaction() as c:
        cur=c.execute('UPDATE applications SET hr_status=? WHERE id=?',(status,int(application_id)))
        if not cur.rowcount:
            raise ValueError('Application not found.')


def interviews(email=None):
    sql = """SELECT a.id, a.applicant_name, a.hr_status, j.title AS job_title,
                    COALESCE(i.status, 'Requested') AS status, i.scheduled_at,
                    COALESCE(i.instructions, '') AS instructions
             FROM applications a JOIN jobs j ON j.id = a.job_id
             LEFT JOIN interviews i ON i.application_id = a.id
             WHERE (i.application_id IS NOT NULL OR a.hr_status = 'Interview Invited')"""
    params = ()
    if email is not None:
        sql += ' AND a.email = ?'
        params = (email.strip().lower(),)
    sql += ' ORDER BY i.scheduled_at IS NULL, i.scheduled_at, a.id DESC'
    with transaction() as c:
        return [dict(row) for row in c.execute(sql, params)]


def get_application(application_id):
    with transaction() as c:
        row = c.execute("""SELECT a.*, j.title AS job_title, j.description, j.requirements,
                                  s.model_id, s.model_version, s.status AS screening_status,
                                  s.fit_label, s.error_details, s.screened_at
                           FROM applications a JOIN jobs j ON a.job_id = j.id
                           LEFT JOIN ai_screenings s ON s.application_id = a.id
                           WHERE a.id = ?""", (int(application_id),)).fetchone()
        return dict(row) if row else None


def save_screening(application_id, model_id, model_version, *, fit_label=None, error_details=None):
    status = 'Screened' if fit_label else 'Screening failed'
    with transaction() as c:
        c.execute("""INSERT INTO ai_screenings
                       (application_id, model_id, model_version, status, fit_label, error_details)
                     VALUES (?, ?, ?, ?, ?, ?)
                     ON CONFLICT(application_id) DO UPDATE SET model_id = excluded.model_id,
                       model_version = excluded.model_version, status = excluded.status,
                       fit_label = excluded.fit_label, error_details = excluded.error_details,
                       screened_at = CURRENT_TIMESTAMP""",
                  (application_id, model_id, model_version, status, fit_label, error_details))
        c.execute('UPDATE applications SET ai_status = ? WHERE id = ?',
                  (fit_label or 'Not screened', application_id))


def save_interview(application_id, status, scheduled_at, instructions):
    if status not in INTERVIEW_STATUSES:
        raise ValueError('Select a valid interview status.')
    if scheduled_at:
        try:
            date = datetime.fromisoformat(scheduled_at)
            if date.tzinfo or len(scheduled_at.strip()) < 16:
                raise ValueError
            scheduled_at = date.isoformat(sep=' ', timespec='seconds')
        except ValueError as exc:
            raise ValueError('Enter a date and time in Asia/Manila.') from exc
    if status == 'Scheduled' and not scheduled_at:
        raise ValueError('Choose a date and time before scheduling.')
    if status == 'Requested':
        scheduled_at = None
    with transaction() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute("""SELECT a.hr_status, i.status AS interview_status
                           FROM applications a LEFT JOIN interviews i ON i.application_id = a.id
                           WHERE a.id = ?""", (int(application_id),)).fetchone()
        if not row:
            raise ValueError('Application not found.')
        if not row['interview_status'] and row['hr_status'] not in ('Shortlisted', 'Interview Invited'):
            raise ValueError('Shortlist or invite this applicant before creating an interview.')
        if status in ('Requested', 'Scheduled') and row['hr_status'] == 'Not Selected':
            raise ValueError('Update the HR decision before inviting this applicant again.')
        c.execute("""INSERT INTO interviews (application_id, status, scheduled_at, instructions)
                     VALUES (?, ?, ?, ?)
                     ON CONFLICT(application_id) DO UPDATE SET status = excluded.status,
                         scheduled_at = excluded.scheduled_at, instructions = excluded.instructions""",
                  (int(application_id), status, scheduled_at, (instructions or '').strip()))
        if status in ('Requested', 'Scheduled'):
            c.execute("UPDATE applications SET hr_status = 'Interview Invited' WHERE id = ?",
                      (int(application_id),))
