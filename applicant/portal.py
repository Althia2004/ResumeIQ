"""Applicant UI and callbacks. Demonstration role switcher is not authorization."""
import re
import shutil
import uuid
from pathlib import Path

import gradio as gr
from database.db import open_jobs, get_job, create_application, applications, ROOT

UPLOAD_DIR = ROOT / 'uploads'
MAX_BYTES = 8 * 1024 * 1024


def choices():
    return [(f"#{j['id']} · {j['title']} — {j['department']}", str(j['id'])) for j in open_jobs()]


def jobs_table():
    return [[j['id'], j['title'], j['department'], j['requirements'], j['status']]
            for j in open_jobs()]


def job_details(job_id):
    if not job_id:
        return 'Choose a vacancy to see its complete description.'
    job = get_job(job_id)
    if not job:
        return 'Job not found.'
    return f"### {job['title']}\n**Department:** {job['department']}\n\n**Description:** {job['description']}\n\n**Requirements:** {job['requirements']}"


def extract_resume(path: Path):
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        import fitz
        with fitz.open(str(path)) as document:
            if len(document) > 25:
                raise ValueError('Please upload a PDF with 25 pages or fewer.')
            return '\n'.join(page.get_text() for page in document)
    if suffix == '.docx':
        from docx import Document
        document=Document(str(path))
        return '\n'.join([p.text for p in document.paragraphs] +
                         [cell.text for table in document.tables for row in table.rows for cell in row.cells])
    raise ValueError('Only PDF and DOCX are supported.')


def submit(job_id, name, email, file_path):
    if not job_id or not name or not email or not file_path:
        return '⚠️ Choose a job, enter your name and email, and upload a resume.'
    path=Path(file_path)
    if path.suffix.lower() not in ('.pdf','.docx') or not path.is_file():
        return '⚠️ Only PDF or DOCX resume files are supported.'
    if path.stat().st_size > MAX_BYTES:
        return '⚠️ Maximum file size: 8 MB.'
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email.strip()):
        return '⚠️ Enter a valid email address.'
    dest=None
    try:
        content=extract_resume(path)
        if len(content.strip()) < 20:
            raise ValueError('Insufficient extractable text. Try a text-based resume.')
        UPLOAD_DIR.mkdir(parents=True,exist_ok=True)
        dest=UPLOAD_DIR / f'{uuid.uuid4().hex}{path.suffix.lower()}'
        shutil.copyfile(path,dest)
        new_id=create_application(job_id,name,email,path.name,dest,content)
        return (f'✅ Application #{new_id} submitted. Current HR status: Submitted. '
                'AI status: Not screened (Model D is not connected yet).')
    except Exception as exc:
        if dest and dest.exists(): dest.unlink()
        return f'⚠️ {exc}'


def my_applications(email):
    if not email.strip():
        return []
    return [[f"APP-{a['id']:04d}",a['job_title'],a['created_at'],a['hr_status']]
            for a in applications(email)]


def build():
    gr.Markdown('## Applicant Workspace')
    gr.Markdown('Browse available jobs, submit a resume, and track the **HR review status** of your applications.')
    with gr.Tab('Browse Jobs'):
        job_grid=gr.Dataframe(headers=['Job ID','Position','Department','Requirements','Status'],
                              value=jobs_table(),interactive=False,label='Current vacancies')
        job_refresh=gr.Button('Refresh vacancies',variant='secondary')
        job_refresh.click(jobs_table,outputs=job_grid)
    with gr.Tab('Apply for Job'):
        selected=gr.Dropdown(choices=choices(),label='Select an open vacancy')
        refresh_choice=gr.Button('Refresh job choices',variant='secondary')
        refresh_choice.click(lambda:gr.update(choices=choices()),outputs=selected)
        details=gr.Markdown('Choose a vacancy to view its description.')
        selected.change(job_details,inputs=selected,outputs=details)
        with gr.Row():
            name=gr.Textbox(label='Full name',placeholder='Enter your name')
            email=gr.Textbox(label='Email',placeholder='name@example.com')
        resume=gr.File(label='Upload resume (PDF or DOCX, max 8MB)',file_types=['.pdf','.docx'],type='filepath')
        submit_button=gr.Button('Submit application',variant='primary')
        notice=gr.Markdown()
        submit_button.click(submit,inputs=[selected,name,email,resume],outputs=notice)
    with gr.Tab('My Applications'):
        gr.Markdown('Enter the same email you used when submitting. **Temporary development view:** not private until authentication is implemented.')
        lookup=gr.Textbox(label='Applicant email')
        check=gr.Button('View my applications',variant='primary')
        data=gr.Dataframe(headers=['Application ID','Job','Submitted','HR status'],interactive=False)
        check.click(my_applications,inputs=lookup,outputs=data)
