"""HR workspace, resume review, and interview scheduling."""
from collections import Counter
from pathlib import Path

import gradio as gr

from database.db import (
    INTERVIEW_STATUSES, ROOT, add_job, all_jobs, applications, get_application,
    interviews, save_interview, update_hr_status,
)
from ml.inference import FIT_LABELS, model_status, predict_fit
from ui import badge, button, date_label, empty, esc, heading, navigation, section, stats, table

PAGES = ("Dashboard", "Job Openings", "Applicants", "AI Resume Analysis", "Interviews")
HR_STATUSES = ("Submitted", "Under Review", "Interview Invited", "Shortlisted", "Not Selected")
RESUME_ROOT = ROOT / "uploads"


def choices(records):
    return [(f"APP-{a['id']:04d} · {a['applicant_name']} — {a['job_title']}", str(a["id"]))
            for a in records]


def options(choices, value):
    return gr.update(choices=choices, value=value if any(key == value for _, key in choices) else None)


def recommendation(record):
    return record["ai_status"] if record["ai_status"] in FIT_LABELS else "Not screened"


def dashboard_data():
    records = applications()
    vacancies = sum(job["status"] == "Open" for job in all_jobs())
    scheduled = sum(row["status"] == "Scheduled" for row in interviews())
    pending = sum(a["hr_status"] in ("Submitted", "Under Review") for a in records)
    breakdown = Counter(recommendation(a) for a in records)
    bars = "".join(f'<div class="screening-bar"><span>{esc(label)}</span>'
                   f'<progress aria-label="{esc(label)}" value="{breakdown[label]}" max="{len(records) or 1}"></progress>'
                   f'<span>{breakdown[label]}</span></div>'
                   for label in ("No Fit", "Potential Fit", "Good Fit", "Not screened"))
    return (
        stats([("Active vacancies", vacancies, "Open to applicants"),
               ("Applications received", len(records), "All submitted applications"),
               ("Awaiting HR review", pending, "Human review required"),
               ("Interviews scheduled", scheduled, "In the interview pipeline")]),
        table(("Applicant", "Position", "AI recommendation"),
              [(a["applicant_name"], a["job_title"], recommendation(a)) for a in records[:5]],
              badges=(2,), empty_message="New applications will appear here."),
        f'<div class="screening-bars">{bars}</div>',
    )


def load_queue(query, job, label, status, selected):
    jobs = [(j["title"], str(j["id"])) for j in all_jobs()]
    if not any(key == job for _, key in jobs):
        job = ""
    job_options = options([("All openings", ""), *jobs], job)
    job = job_options["value"]
    term = (query or "").strip().casefold()
    records = [a for a in applications()
               if (not job or str(a["job_id"]) == job)
               and (not label or recommendation(a) == label)
               and (not status or a["hr_status"] == status)
               and term in f"{a['applicant_name']} {a['email']} {a['job_title']} APP-{a['id']:04d} #{a['id']}".casefold()]
    roster = table(("Applicant", "Applied role", "AI screening", "HR status"),
                   [(a["applicant_name"], a["job_title"], recommendation(a), a["hr_status"]) for a in records],
                   badges=(2, 3), empty_message="No applications match these filters.")
    return job_options, roster, options(choices(records), selected)


def profile(app_id):
    record = get_application(app_id) if app_id else None
    if not record:
        return empty("Choose an application to review."), gr.update(value=None, interactive=False), None
    source = Path(record["resume_path"]).resolve()
    download = source if source.is_relative_to(RESUME_ROOT.resolve()) and source.is_file() else None
    text = (f"<div class='job-info'><h3>{esc(record['applicant_name'])}</h3>"
            f"<p class='muted'>{esc(record['job_title'])} · APP-{record['id']:04d} · {esc(record['email'])}</p>"
            f"<h3>Job description</h3><p class='preview'>{esc(record['description'])}</p>"
            f"<h3>Requirements</h3><p class='preview'>{esc(record['requirements'])}</p>"
            f"<h3>Extracted resume text</h3><pre class='preview resume-text' tabindex='0' "
            f"aria-label='Extracted resume text'>{esc(record['resume_text'][:6000])}</pre></div>")
    return text, gr.update(value=str(download) if download else None, interactive=bool(download)), record["hr_status"]


def screening(app_id):
    record = get_application(app_id) if app_id else None
    fit = predict_fit(record["resume_text"], record["description"]) if record else None
    if fit in FIT_LABELS:
        return f"<p>{badge(fit)}</p><p class='muted'>Enhanced SVM · Model D</p>"
    return f"<p>{badge('Model Not Connected')}</p><p class='muted'>{esc(model_status())}</p>"


def save_job(title, department, description, requirements):
    try:
        job_id = add_job(title, department, description, requirements)
    except ValueError as error:
        return f"⚠️ {error}"
    return f"✅ Vacancy #{job_id} created and open to applicants."


def save_status(app_id, status):
    if not app_id or not status:
        return "⚠️ Select an application and an HR status."
    try:
        update_hr_status(app_id, status)
    except ValueError as error:
        return f"⚠️ {error}"
    return f"✅ HR status saved as **{status}**."


def interview_data(selected):
    records = interviews()
    interview_ids = {row["id"] for row in records}
    shortlist = [a for a in applications() if a["hr_status"] == "Shortlisted"]
    eligible = records + [row for row in shortlist if row["id"] not in interview_ids]
    metrics = stats([(status, sum(row["status"] == status for row in records), "")
                     for status in INTERVIEW_STATUSES if status != "Cancelled"])
    schedule = table(("Candidate", "Position", "Schedule", "Interview status"),
                     [(row["applicant_name"], row["job_title"],
                       date_label(row["scheduled_at"], include_time=True), row["status"]) for row in records],
                     badges=(3,), empty_message="Interview requests and scheduled sessions will appear here.")
    candidates = table(("Candidate", "Position", "Application"),
                       [(row["applicant_name"], row["job_title"], f"APP-{row['id']:04d}") for row in shortlist],
                       empty_message="No applicants are currently shortlisted.")
    return metrics, schedule, candidates, options(choices(eligible), selected)


def interview_fields(app_id):
    existing = next((row for row in interviews() if str(row["id"]) == app_id), None) if app_id else None
    if not existing:
        return "Requested", None, ""
    return existing["status"], existing["scheduled_at"], existing["instructions"]


def save_schedule(app_id, status, date, instructions):
    try:
        if not app_id:
            raise ValueError("Select a shortlisted or invited applicant.")
        save_interview(app_id, status, date, instructions)
    except ValueError as error:
        return f"⚠️ {error}", *[gr.skip() for _ in range(7)]
    return f"✅ Interview status saved as **{status}**.", *interview_data(app_id), *interview_fields(app_id)


def review_controls():
    text = gr.HTML(empty("Choose an application to review."), padding=False)
    download = gr.DownloadButton("Download uploaded resume", interactive=False, scale=0)
    return text, download


def build(nav, role):
    with gr.Column(elem_classes="portal-page") as dashboard:
        create = heading("Recruitment dashboard", "Overview of vacancies, applications and AI-assisted review.", "+ Create job")
        with gr.Column(elem_classes="page-body"):
            metrics = gr.HTML(padding=False)
            with gr.Row(elem_classes="split"):
                with gr.Column(scale=2, elem_classes="section-card"):
                    section("Recent applications")
                    latest = gr.HTML(padding=False)
                    view_queue = button("View applicants")
                with gr.Column(scale=1, elem_classes="stack"):
                    with gr.Column(elem_classes="section-card"):
                        section("Screening overview")
                        labels = gr.HTML(padding=False)
                    with gr.Column(elem_classes="section-card"):
                        section("Review reminder")
                        gr.HTML("<p class='muted'>Review the applicant evidence before recording an HR decision.</p>",
                                padding=False)

    with gr.Column(visible=False, elem_classes="portal-page") as jobs:
        new_opening = heading("Job openings", "Manage roles and define job requirements for screening.", "+ New opening")
        with gr.Column(elem_classes="page-body"):
            with gr.Column(elem_classes="section-card") as job_form:
                section("Create a job opening")
                with gr.Row():
                    title = gr.Textbox(label="Job title", placeholder="e.g. Junior Web Developer")
                    department = gr.Textbox(label="Department", placeholder="e.g. Engineering")
                with gr.Row():
                    description = gr.Textbox(label="Job description", lines=2)
                    requirements = gr.Textbox(label="Requirements", lines=2)
                with gr.Row():
                    add = button("Create vacancy", primary=True)
                    hide_form = button("Hide form")
                job_notice = gr.Markdown(elem_classes="feedback")
            with gr.Row(elem_classes="bar"):
                section("Current roles")
                reload_jobs = button("Refresh openings")
            job_list = gr.Column(elem_classes="stack")

    with gr.Column(visible=False, elem_classes="portal-page") as applicants:
        heading("Applicants", "Review submissions and filter screening recommendations.")
        with gr.Column(elem_classes="page-body"):
            with gr.Row(elem_classes=["section-card", "bar"]):
                search = gr.Textbox(label="Search applicants", placeholder="Name, email, role or ID", scale=2)
                job_filter = gr.Dropdown(label="Job opening", choices=[("All openings", "")], value="")
                ai_filter = gr.Dropdown(label="Recommendation", value="",
                                        choices=[("All recommendations", ""), *FIT_LABELS, "Not screened"])
                hr_filter = gr.Dropdown(label="HR status", choices=[("All statuses", ""), *HR_STATUSES], value="")
                refresh_queue = button("Refresh")
            with gr.Column(elem_classes="section-card"):
                section("Applicant queue")
                queue = gr.HTML(padding=False)
            with gr.Column(elem_classes=["section-card", "details-form"]):
                section("Review applicant")
                applicant_choice = gr.Dropdown(label="Application", choices=[])
                queue_profile, queue_resume = review_controls()
                with gr.Row(elem_classes="bar"):
                    queue_status = gr.Dropdown(label="Manual HR status", choices=HR_STATUSES, value=None)
                    queue_save = button("Save HR status", primary=True)
                    open_analysis = button("Open AI analysis")
                queue_notice = gr.Markdown(elem_classes="feedback")

    with gr.Column(visible=False, elem_classes="portal-page") as analysis:
        heading("AI resume analysis", "Inspect screening recommendations and applicant evidence.")
        with gr.Column(elem_classes="page-body"):
            with gr.Row(elem_classes=["section-card", "bar"]):
                analysis_choice = gr.Dropdown(label="Application to analyze", choices=[])
                refresh_analysis = button("Refresh applicants")
            with gr.Row(elem_classes="split"):
                with gr.Column(scale=2, elem_classes="section-card"):
                    section("Applicant profile")
                    evidence, download = review_controls()
                with gr.Column(scale=1, elem_classes="stack"):
                    with gr.Column(elem_classes="section-card"):
                        section("AI screening recommendation")
                        result = gr.HTML(screening(None), padding=False)
                    with gr.Column(elem_classes="section-card"):
                        section("Human review")
                        analysis_status = gr.Dropdown(label="Manual HR status", choices=HR_STATUSES, value=None)
                        analysis_save = button("Save HR status", primary=True)
                        analysis_notice = gr.Markdown(elem_classes="feedback")

    with gr.Column(visible=False, elem_classes="portal-page") as interview_page:
        edit_interview = heading("Interviews", "Coordinate interview requests, schedules and follow-up.", "+ Schedule interview")
        with gr.Column(elem_classes="page-body"):
            with gr.Column(elem_classes=["section-card", "pipeline"]):
                section("Interview pipeline")
                pipeline = gr.HTML(padding=False)
            with gr.Column(visible=False, elem_classes="section-card") as interview_form:
                section("Schedule or update an interview")
                with gr.Row():
                    interview_choice = gr.Dropdown(label="Shortlisted or invited applicant", choices=[])
                    status_choice = gr.Dropdown(label="Interview status", choices=INTERVIEW_STATUSES, value="Requested")
                date = gr.DateTime(label="Interview date and time (Asia/Manila)", type="string",
                                   timezone="Asia/Manila", interactive=True)
                instructions = gr.Textbox(label="Instructions shown to the applicant", lines=2)
                with gr.Row():
                    schedule_button = button("Save interview", primary=True)
                    close_form = button("Close form")
                interview_notice = gr.Markdown(elem_classes="feedback")
            with gr.Column(elem_classes="section-card"):
                section("Interview queue")
                schedule = gr.HTML(padding=False)
            with gr.Column(elem_classes="section-card"):
                section("Shortlisted applicants")
                shortlisted = gr.HTML(padding=False)
                refresh_interviews = button("Refresh interview queue")

    navigation(nav, PAGES, [dashboard, jobs, applicants, analysis, interview_page])
    create.click(lambda: ("Job Openings", gr.update(visible=True)), outputs=[nav, job_form],
                 queue=False, show_progress="hidden")
    new_opening.click(lambda: gr.update(visible=True), outputs=job_form, queue=False)
    hide_form.click(lambda: gr.update(visible=False), outputs=job_form, queue=False)
    view_queue.click(lambda: "Applicants", outputs=nav, queue=False)
    add.click(save_job, [title, department, description, requirements], job_notice, api_name="create_job")

    with job_list:
        @gr.render(triggers=[nav.change, role.change, reload_jobs.click, job_notice.change],
                   inputs=[nav, role], show_progress="hidden")
        def render_jobs(page, workspace):
            if page != "Job Openings" or workspace != "HR":
                return
            counts = {}
            for record in applications():
                job_id = record["job_id"]
                counts[job_id] = counts.get(job_id, 0) + 1
            for vacancy in all_jobs():
                job_id = vacancy["id"]
                with gr.Accordion(f"{vacancy['title']} · {vacancy['department']} · {vacancy['status']}", open=False,
                                  elem_classes=["section-card", "job-opening"], key=("opening", job_id)):
                    gr.HTML(f"<p>{badge(vacancy['status'])} <span class='muted'>{counts.get(job_id, 0)} applications</span></p>"
                            f"<p class='preview'>{esc(vacancy['description'])}</p><h3>Requirements</h3>"
                            f"<p class='preview'>{esc(vacancy['requirements'])}</p>", padding=False)

    queue_inputs = [search, job_filter, ai_filter, hr_filter, applicant_choice]
    queue_outputs = [job_filter, queue, applicant_choice]
    gr.on([search.input, job_filter.input, ai_filter.input, hr_filter.input, refresh_queue.click],
          load_queue, queue_inputs, queue_outputs, show_progress="hidden")
    applicant_choice.change(profile, applicant_choice, [queue_profile, queue_resume, queue_status],
                            show_progress="hidden")
    queue_save.click(save_status, [applicant_choice, queue_status], queue_notice, api_name="update_hr_status").then(
        load_queue, queue_inputs, queue_outputs, show_progress="hidden")

    def choose_analysis(selected):
        return options(choices(applications()), selected), "AI Resume Analysis"

    open_analysis.click(choose_analysis, applicant_choice, [analysis_choice, nav], show_progress="hidden")
    refresh_analysis.click(lambda value: options(choices(applications()), value),
                           analysis_choice, analysis_choice, show_progress="hidden")
    analysis_choice.change(profile, analysis_choice, [evidence, download, analysis_status], show_progress="hidden")
    analysis_choice.change(screening, analysis_choice, result, show_progress="hidden")
    analysis_save.click(save_status, [analysis_choice, analysis_status], analysis_notice)

    edit_interview.click(lambda: gr.update(visible=True), outputs=interview_form, queue=False)
    close_form.click(lambda: gr.update(visible=False), outputs=interview_form, queue=False)
    interview_inputs = [interview_choice, status_choice, date, instructions]
    interview_outputs = [pipeline, schedule, shortlisted, interview_choice]
    interview_choice.change(interview_fields, interview_choice, [status_choice, date, instructions],
                            show_progress="hidden")
    refresh_interviews.click(interview_data, interview_choice, interview_outputs, show_progress="hidden")
    schedule_button.click(save_schedule, interview_inputs,
                          [interview_notice, *interview_outputs, status_choice, date, instructions],
                          api_name="save_interview")

    def refresh_page(page, workspace, query, job, fit, status, selected, for_analysis, for_interview):
        updates = [gr.skip() for _ in range(11)]
        if workspace != "HR":
            return updates
        if page == "Dashboard":
            updates[:3] = dashboard_data()
        elif page == "Applicants":
            updates[3:6] = load_queue(query, job, fit, status, selected)
        elif page == "AI Resume Analysis":
            updates[6] = options(choices(applications()), for_analysis)
        elif page == "Interviews":
            updates[7:11] = interview_data(for_interview)
        return updates

    gr.on([nav.change, role.change], refresh_page,
          [nav, role, *queue_inputs, analysis_choice, interview_choice],
          [metrics, latest, labels, *queue_outputs, analysis_choice, *interview_outputs],
          show_progress="hidden")
