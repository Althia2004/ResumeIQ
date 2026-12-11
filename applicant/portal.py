"""Applicant pages and resume submission callbacks."""
import logging
import re
import shutil
import uuid
from functools import partial
from pathlib import Path

import gradio as gr

from database.db import ROOT, applications, create_application, get_job, interviews, open_jobs
from ml.inference import screen_application
from ui import badge, button, date_label, empty, esc, heading, navigation, section, stats, table

UPLOAD_DIR = ROOT / "uploads"
MAX_BYTES = 8 * 1024 * 1024
LOGGER = logging.getLogger(__name__)


def choices():
    return [(f"#{job['id']} · {job['title']} — {job['department']}", str(job["id"]))
            for job in open_jobs()]


def extract_resume(path: Path):
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        import pymupdf
        with pymupdf.open(str(path)) as document:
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
    try:
        content = extract_resume(path)
    except ValueError as exc:
        return f'⚠️ {exc}'
    except Exception as exc:
        LOGGER.warning("Resume extraction failed (%s).", type(exc).__name__)
        return '⚠️ The resume could not be read. Upload a valid, text-based PDF or DOCX.'
    if len(content.strip()) < 20:
        return '⚠️ Insufficient extractable text. Try a text-based resume.'

    dest = UPLOAD_DIR / f'{uuid.uuid4().hex}{path.suffix.lower()}'
    try:
        UPLOAD_DIR.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,dest)
        new_id = create_application(job_id, name, email, path.name, dest, content)
    except ValueError as exc:
        dest.unlink(missing_ok=True)
        return f'⚠️ {exc}'
    except Exception as exc:
        LOGGER.warning("Application save failed (%s).", type(exc).__name__)
        dest.unlink(missing_ok=True)
        return '⚠️ The application could not be saved. Please try again.'

    # Screening errors must not roll back the application or remove its original resume.
    try:
        screen_application(new_id)
    except Exception as exc:
        LOGGER.warning("Could not save screening for application %s (%s).", new_id, type(exc).__name__)
    return f'✅ Application #{new_id} submitted. Current HR status: Submitted.'




PAGES = ("Dashboard", "Browse Jobs", "Apply for Job", "My Applications", "Interviews")
PUBLISHED_INTERVIEW_STATUSES = {"Needs follow-up": "Awaiting update"}


def applicant_records(email):
    return applications(email) if (email or "").strip() else []


def overview(email=""):
    records = applicant_records(email)
    invites = interviews(email) if (email or "").strip() else []
    upcoming = [row for row in invites if row["status"] in ("Requested", "Scheduled")]
    numbers = stats([
        ("Applications submitted", len(records), "Across available openings"),
        ("Under HR review", sum(row["hr_status"] == "Under Review" for row in records),
         "Awaiting an HR update"),
        ("Interview invitations", len(upcoming), "Requested or scheduled"),
    ])
    recent = table(("Position", "HR status"),
                   [(a["job_title"], a["hr_status"]) for a in records[:5]], badges=(1,),
                   empty_message="Enter your application email to see recent submissions."
                   if not (email or "").strip() else "No applications found for this email.")
    reminder = "<p class='muted'>Interview invitations will appear here when HR requests a follow-up.</p>"
    if upcoming:
        interview = upcoming[0]
        reminder = (f"<h3>{esc(interview['job_title'])}</h3>"
                    f"<p class='muted'>{esc(date_label(interview['scheduled_at'], include_time=True))}</p>")
    return numbers, recent, reminder


def my_applications(email):
    return table(("Application", "Position", "Submitted", "HR status"),
                 [(f"APP-{a['id']:04d}", a["job_title"], date_label(a["created_at"]), a["hr_status"])
                  for a in applicant_records(email)], badges=(3,),
                 empty_message="No applications found. Check the email used to apply.")


def interview_table(email):
    records = interviews(email) if (email or "").strip() else []
    return table(("Position", "Schedule", "Interview status", "HR instructions"),
                 [(row["job_title"], date_label(row["scheduled_at"], include_time=True),
                   PUBLISHED_INTERVIEW_STATUSES.get(row["status"], row["status"]),
                   row["instructions"] or "No instructions yet.") for row in records],
                 badges=(2,), empty_message="No interviews found for this email.")


def matching_jobs(query, department):
    term = (query or "").strip().casefold()
    return [job for job in open_jobs()
            if (not department or job["department"] == department)
            and term in " ".join(job[key] for key in ("title", "department", "requirements")).casefold()]


def details(job_id):
    job = get_job(job_id) if job_id else None
    if not job:
        return empty("Choose a vacancy to see its description and requirements.")
    return (f"<div class='job-info'><h3>{esc(job['title'])}</h3>"
            f"<p class='muted'>{esc(job['department'])} · {esc(job['status'])}</p>"
            f"<p class='preview'>{esc(job['description'])}</p>"
            f"<p class='preview'><strong>Requirements</strong> · {esc(job['requirements'])}</p></div>")


def build(app, nav, role):
    intro_stats, intro_recent, intro_reminder = overview()
    with gr.Column(elem_classes="portal-page") as dashboard:
        heading("Applicant Dashboard", "Track your applications and discover new opportunities.")
        with gr.Column(elem_classes="page-body"):
            with gr.Column(elem_classes="hero"):
                gr.HTML("<h2>Find your next opportunity with ResumeIQ.</h2>"
                        "<p>Explore vacancies, upload your resume, and track updates from HR.</p>", padding=False)
                explore = button("Explore open jobs")
            metrics = gr.HTML(intro_stats, padding=False)
            with gr.Row(elem_classes="split"):
                with gr.Column(scale=2, elem_classes="section-card"):
                    section("Recent applications")
                    with gr.Row(elem_classes="bar"):
                        overview_email = gr.Textbox(label="Application email", placeholder="name@example.com")
                        overview_refresh = button("Refresh")
                    recent = gr.HTML(intro_recent, padding=False)
                with gr.Column(scale=1, elem_classes="section-card"):
                    section("Interview reminders")
                    reminder = gr.HTML(intro_reminder, padding=False)
                    view_interviews = button("View interviews", primary=True)

    with gr.Column(visible=False, elem_classes="portal-page") as browse:
        heading("Browse Job Openings", "Explore available positions and review the requirements before applying.")
        with gr.Column(elem_classes="page-body"):
            with gr.Row(elem_classes=["section-card", "bar"]):
                search = gr.Textbox(label="Search openings", placeholder="Job title, department, or skill", scale=2)
                departments = gr.Dropdown(label="Department", choices=[("All departments", "")], value="")
                refresh_jobs = button("Refresh openings")
            listings = gr.Row(elem_classes="job-grid")

    with gr.Column(visible=False, elem_classes="portal-page") as apply:
        heading("Apply for a Job", "Submit a resume for HR consideration.")
        with gr.Column(elem_classes="page-body"):
            with gr.Row(elem_classes="split"):
                with gr.Column(scale=2, elem_classes="section-card"):
                    section("Submit an application")
                    with gr.Row():
                        name = gr.Textbox(label="Full name", placeholder="Enter your name")
                        email = gr.Textbox(label="Email address", placeholder="name@example.com")
                    with gr.Row(elem_classes="bar"):
                        position = gr.Dropdown(label="Position applied for", choices=[])
                        refresh_positions = button("Refresh openings")
                    job_details = gr.HTML(details(None), padding=False)
                    resume = gr.File(label="Resume upload", file_types=[".pdf", ".docx"],
                                     type="filepath", elem_classes="resume-upload")
                    gr.HTML("<p class='muted'>PDF or DOCX, up to 8 MB.</p>", padding=False)
                    submit_application = button("Submit application", primary=True)
                    submission = gr.Markdown(elem_classes="feedback")
                with gr.Column(scale=1, elem_classes="stack"):
                    with gr.Column(elem_classes="section-card"):
                        section("How it works")
                        gr.Markdown("1. Submit your application.\n2. HR reviews your qualifications.\n"
                                    "3. Check for an interview invitation and review updates.")

    with gr.Column(visible=False, elem_classes="portal-page") as tracking:
        browse_from_history = heading("My Applications", "Follow the review updates recorded by HR.", "Browse open jobs")
        with gr.Column(elem_classes="page-body"):
            with gr.Column(elem_classes="section-card"):
                section("Application history")
                with gr.Row(elem_classes="bar"):
                    lookup = gr.Textbox(label="Application email", placeholder="name@example.com")
                    check = button("Refresh applications", primary=True)
                history = gr.HTML(empty("Enter the email you used to apply."), padding=False)

    with gr.Column(visible=False, elem_classes="portal-page") as interview_page:
        heading("Interviews", "Review interview invitations, schedules and instructions from HR.")
        with gr.Column(elem_classes="page-body"):
            with gr.Column(elem_classes="section-card"):
                section("Interview invitations")
                with gr.Row(elem_classes="bar"):
                    interview_email = gr.Textbox(label="Application email", placeholder="name@example.com")
                    load_interviews = button("Refresh invitations", primary=True)
                invitations = gr.HTML(empty("Enter the email you used to apply."), padding=False)

    navigation(nav, PAGES, [dashboard, browse, apply, tracking, interview_page])

    def refresh_openings(current_department):
        values = sorted({job["department"] for job in open_jobs()}, key=str.casefold)
        return gr.update(choices=[("All departments", ""), *values],
                         value=current_department if current_department in values else "")

    def update_position(selected):
        openings = choices()
        return gr.update(choices=openings, value=selected if any(value == selected for _, value in openings) else None)

    def refresh_page(page, workspace, department, selected, dashboard_email, history_email, invite_email):
        outputs = [gr.skip() for _ in range(7)]
        if workspace != "Applicant":
            return outputs
        if page == "Browse Jobs":
            outputs[0] = refresh_openings(department)
        elif page == "Apply for Job":
            outputs[1] = update_position(selected)
        elif page == "Dashboard":
            outputs[2:5] = overview(dashboard_email)
        elif page == "My Applications" and (history_email or "").strip():
            outputs[5] = my_applications(history_email)
        elif page == "Interviews" and (invite_email or "").strip():
            outputs[6] = interview_table(invite_email)
        return outputs

    gr.on([nav.change, role.change], refresh_page,
          [nav, role, departments, position, overview_email, lookup, interview_email],
          [departments, position, metrics, recent, reminder, history, invitations], show_progress="hidden")
    app.load(refresh_openings, departments, departments, show_progress="hidden")
    refresh_jobs.click(refresh_openings, departments, departments, show_progress="hidden")
    refresh_positions.click(update_position, position, position, show_progress="hidden")
    position.change(details, position, job_details, show_progress="hidden")

    for action in (explore, browse_from_history):
        action.click(lambda: "Browse Jobs", outputs=nav, queue=False, show_progress="hidden")
    view_interviews.click(lambda address: (address, "Interviews"), overview_email,
                          [interview_email, nav], queue=False, show_progress="hidden")
    gr.on([overview_refresh.click, overview_email.submit], overview, overview_email, [metrics, recent, reminder])
    gr.on([check.click, lookup.submit], my_applications, lookup, history)
    gr.on([load_interviews.click, interview_email.submit], interview_table, interview_email, invitations)

    def submit_and_track(job_id, applicant_name, address, file_path):
        message = submit(job_id, applicant_name, address, file_path)
        if not message.startswith("✅"):
            return message, gr.skip(), gr.skip(), gr.skip()
        return message, address.strip(), address.strip(), address.strip()

    submit_application.click(submit_and_track, [position, name, email, resume],
                             [submission, overview_email, lookup, interview_email],
                             api_name="submit_application")

    def apply_to(job_id):
        openings = choices()
        selected = job_id if any(value == job_id for _, value in openings) else None
        notice = "" if selected else "This opening is no longer available."
        return gr.update(choices=openings, value=selected), notice, "Apply for Job"

    with listings:
        @gr.render(inputs=[search, departments],
                   triggers=[search.input, departments.change, refresh_jobs.click, nav.change, role.change, app.load],
                   show_progress="hidden")
        def job_cards(query, department):
            matches = matching_jobs(query, department)
            if not matches:
                gr.HTML(empty("No open jobs match this search."), padding=False)
            for job in matches:
                with gr.Column(elem_classes="section-card", key=("job", job["id"])):
                    gr.HTML(f"<div class='job-info'><div>{badge(job['department'])} {badge(job['status'])}</div>"
                            f"<h3>{esc(job['title'])}</h3><p class='muted'>{esc(job['description'])}</p>"
                            f"<p class='muted'>{esc(job['requirements'])}</p></div>", padding=False)
                    action = button("View & apply", primary=True, key=("apply", job["id"]))
                    action.click(partial(apply_to, str(job["id"])), outputs=[position, submission, nav],
                                 show_progress="hidden")
