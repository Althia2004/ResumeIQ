"""ResumeIQ SQLite storage. Local development only: no authentication yet."""
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / 'database' / 'resumeiq.db'


def connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    con.execute('PRAGMA busy_timeout = 15000')
    return con


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as c:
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
    with connect() as c:
        return [dict(r) for r in c.execute('SELECT * FROM jobs WHERE status="Open" ORDER BY id DESC')]


def all_jobs():
    with connect() as c:
        return [dict(r) for r in c.execute('SELECT * FROM jobs ORDER BY id DESC')]


def get_job(job_id):
    with connect() as c:
        row = c.execute('SELECT * FROM jobs WHERE id=?', (int(job_id),)).fetchone()
        return dict(row) if row else None


def add_job(title, department, description, requirements):
    if not all([str(x).strip() for x in (title, department, description, requirements)]):
        raise ValueError('Complete all job fields before saving.')
    with connect() as c:
        cur = c.execute('INSERT INTO jobs(title,department,description,requirements) VALUES(?,?,?,?)',
                        (title.strip(),department.strip(),description.strip(),requirements.strip()))
        return cur.lastrowid


def create_application(job_id, name, email, stored_name, stored_path, resume_text):
    name, email = name.strip(), email.strip().lower()
    if not name or not email or '@' not in email:
        raise ValueError('Enter a name and valid email address.')
    if not resume_text.strip():
        raise ValueError('Could not extract text from this resume. Please use a text-based PDF or DOCX.')
    with connect() as c:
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
                  j.id AS job_id,j.title AS job_title,j.description,j.requirements
           FROM applications a JOIN jobs j ON a.job_id=j.id'''
    args=()
    if email:
        sql += ' WHERE a.email=?'
        args=(email.strip().lower(),)
    sql += ' ORDER BY a.id DESC'
    with connect() as c:
        return [dict(r) for r in c.execute(sql,args)]


def update_hr_status(application_id, status):
    statuses={'Submitted','Under Review','Interview Invited','Shortlisted','Not Selected'}
    if status not in statuses:
        raise ValueError('Invalid HR status.')
    with connect() as c:
        cur=c.execute('UPDATE applications SET hr_status=? WHERE id=?',(status,int(application_id)))
        if not cur.rowcount:
            raise ValueError('Application not found.')
