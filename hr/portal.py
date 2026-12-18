"""HR workspace, resume review, and interview scheduling."""
from collections import Counter
from datetime import UTC, datetime
import logging
import math
from zoneinfo import ZoneInfo

import gradio as gr

from database.db import (
    INTERVIEW_STATUSES, ROOT, add_job, all_jobs, applicant_page, applications, get_application,
    interviews, save_interview, update_hr_status,
)
from hr.access import authorized, hr_only, resume_source
from ml.inference import FIT_LABELS, reproduced_scores, screen_application
from ui import badge, button, date_label, empty, esc, heading, navigation, section, stats, table

PAGES = ("Dashboard", "Job Openings", "Applicants", "AI Resume Analysis", "Interviews")
HR_STATUSES = ("Submitted", "Under Review", "Interview Invited", "Shortlisted", "Not Selected")
RESUME_ROOT = ROOT / "uploads"
LOGGER = logging.getLogger(__name__)
MANILA = ZoneInfo("Asia/Manila")


def choices(records):
    return [(f"APP-{a['id']:04d} · {a['applicant_name']} — {a['job_title']}", str(a["id"]))
            for a in records]


def options(choices, value):
    return gr.update(choices=choices, value=value if any(key == value for _, key in choices) else None)


def recommendation(record):
    if record["screening_status"] == "Screened" and record["ai_status"] in FIT_LABELS:
        return record["ai_status"]
    if record["screening_status"] == "Screening failed":
        return "Screening failed"
    return "Not screened"


def dashboard_data():
    records = applications()
    vacancies = sum(job["status"] == "Open" for job in all_jobs())
    scheduled = sum(row["status"] == "Scheduled" for row in interviews())
    pending = sum(a["hr_status"] in ("Submitted", "Under Review") for a in records)
    breakdown = Counter(recommendation(a) for a in records)
    categories = ("No Fit", "Potential Fit", "Good Fit", "Not screened")
    if breakdown["Screening failed"]:
        categories = (*categories, "Screening failed")
    bars = "".join(f'<div class="screening-bar"><span>{esc(label)}</span>'
                   f'<progress aria-label="{esc(label)}" value="{breakdown[label]}" max="{len(records) or 1}"></progress>'
                   f'<span>{breakdown[label]}</span></div>'
                   for label in categories)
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


def load_queue(query, job, label, status, selected, page=1):
    jobs = [(j["title"], str(j["id"])) for j in all_jobs()]
    if not any(key == job for _, key in jobs):
        job = ""
    job_options = options([("All openings", ""), *jobs], job)
    job = job_options["value"]
    records, total, page, pages, offset = applicant_page(query, job, label, status, page)
    roster = table(("Applicant", "Applied role", "AI screening", "HR status"),
                   [(a["applicant_name"], a["job_title"], recommendation(a), a["hr_status"]) for a in records],
                   badges=(2, 3), empty_message="No applications match these filters.")
    summary = (f'<span class="muted" role="status">Showing {offset + bool(total)}–'
               f'{offset + len(records)} of {total} applicants</span>')
    start = max(1, min(page - 2, pages - 4))
    numbers = [str(i) for i in range(start, min(start + 5, pages + 1))]
    return (job_options, roster, options(choices(records), selected), summary,
            gr.update(choices=numbers, value=str(page)), gr.update(interactive=page > 1),
            gr.update(interactive=page < pages))


def profile(app_id):
    record = get_application(app_id) if app_id else None
    if not record:
        return empty("Choose an application to review."), "", None
    source = resume_source(record, RESUME_ROOT)
    download = (f'<a class="resume-download" href="/hr/resumes/{record["id"]}">Download uploaded resume</a>'
                if source else empty("Original resume file unavailable."))
    text = (f"<div class='job-info'><h3>{esc(record['applicant_name'])}</h3>"
            f"<p class='muted'>{esc(record['job_title'])} · APP-{record['id']:04d} · {esc(record['email'])}</p>"
            f"<h3>Job description</h3><p class='preview'>{esc(record['description'])}</p>"
            f"<h3>Requirements</h3><p class='preview'>{esc(record['requirements'])}</p>"
            f"<h3>Extracted resume text</h3><pre class='preview resume-text' tabindex='0' "
            f"aria-label='Extracted resume text'>{esc(record['resume_text'][:6000])}</pre></div>")
    return text, download, record["hr_status"]


def score_breakdown(record):
    scores = reproduced_scores(record)
    if (not scores or len(scores) != len(FIT_LABELS)
            or not all(isinstance(x, (float, int)) and math.isfinite(x) for x in scores)
            or FIT_LABELS[scores.index(max(scores))] != record["fit_label"]):
        return '<p class="muted">Score breakdown unavailable. The saved result could not be verified.</p>'

    # Stable softmax for display only. Allocate tenths by largest remainder to total 100.0%.
    peak = max(scores)
    weights = [math.exp(score - peak) for score in scores]
    exact = [1000 * weight / sum(weights) for weight in weights]
    units = [math.floor(value) for value in exact]
    order = sorted(range(len(units)), key=lambda i: exact[i] - units[i], reverse=True)
    for i in order[:1000 - sum(units)]:
        units[i] += 1
    bars = "".join(
        f'<div class="screening-bar"><span>{label}</span>'
        f'<progress aria-label="{label} normalized decision-score share" '
        f'value="{share}" max="1000"></progress><strong>{share / 10:.1f}%</strong></div>'
        for label, share in zip(FIT_LABELS, units)
    )
    raw = " / ".join(f"{score:+.4f}" for score in scores)
    return ('<div class="score-breakdown"><strong>Normalized decision-score shares</strong>'
            '<p class="muted">Not probabilities or confidence. Softmax applied to scores '
            'recomputed from the current resume and job.</p>'
            f'<div class="screening-bars">{bars}</div>'
            f'<p class="muted">Raw scores in the same order<br>{raw}</p></div>')


def screening(app_id):
    record = get_application(app_id) if app_id else None
    if not record:
        return empty("Choose an application to view its saved screening result.")
    if not record["screening_status"]:
        return f"<p>{badge('Not screened')}</p><p class='muted'>Score breakdown unavailable. Run Model D to screen this application.</p>"

    date = datetime.fromisoformat(record["screened_at"]).replace(tzinfo=UTC).astimezone(MANILA)
    model = f"<p class='muted'>Enhanced SVM · Model D · {esc(record['model_version'][:12])}</p>"
    if record["screening_status"] == "Screening failed":
        return (f"<p>{badge('Screening failed')}</p>{model}"
                f"<p class='muted'>Last attempt {esc(date_label(date.isoformat(), include_time=True))}</p>"
                f"<p>{esc(record['error_details'])}</p><p class='muted'>Score breakdown unavailable.</p>")
    return (f"<p>{badge(record['fit_label'])}</p>{model}"
            f"<p class='muted'>Screened on {esc(date_label(date.isoformat(), include_time=True))}</p>"
            f"{score_breakdown(record)}"
            "<p class='muted'>Experimental recommendation from synthetic AI-labeled research data. "
            "Review the resume and record the HR decision independently.</p>")


def screen_selected(app_id):
    if not app_id:
        return "⚠️ Choose an application to screen."
    try:
        status = screen_application(app_id)
    except Exception as exc:
        LOGGER.warning("Could not save manual screening for application %s (%s).", app_id, type(exc).__name__)
        return "⚠️ The screening attempt could not be saved. Please try again."
    if status == "Screened":
        return "✅ Screening complete. The recommendation was saved."
    return "⚠️ Screening failed. See the details above."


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
    download = gr.HTML(padding=False)
    return text, download


def render_jobs():
    counts = Counter(record["job_id"] for record in applications())
    openings = []
    for vacancy in all_jobs():
        job_id = vacancy["id"]
        openings.append(
            f'<details class="section-card job-opening"><summary><strong>{esc(vacancy["title"])}</strong>'
            f'<span class="muted">{esc(vacancy["department"])} · {counts[job_id]} applications</span>'
            f'{badge(vacancy["status"])}</summary><p class="preview">{esc(vacancy["description"])}</p>'
            f'<h3>Requirements</h3><p class="preview">{esc(vacancy["requirements"])}</p></details>'
        )
    return '<div class="job-list">' + "".join(openings) + "</div>" if openings else empty("No current roles.")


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
            job_list = gr.HTML(padding=False)

    with gr.Column(visible=False, elem_classes="portal-page") as applicants:
        heading("Applicants", "Review submissions and filter screening recommendations.")
        with gr.Column(elem_classes="page-body"):
            with gr.Row(elem_classes=["section-card", "bar"]):
                search = gr.Textbox(label="Search applicants", placeholder="Name, email, role or ID", scale=2)
                job_filter = gr.Dropdown(label="Job opening", choices=[("All openings", "")], value="")
                ai_filter = gr.Dropdown(label="Recommendation", value="",
                                        choices=[("All recommendations", ""), *FIT_LABELS,
                                                 "Not screened", "Screening failed"])
                hr_filter = gr.Dropdown(label="HR status", choices=[("All statuses", ""), *HR_STATUSES], value="")
                refresh_queue = button("Refresh")
            with gr.Column(elem_classes="section-card"):
                section("Applicant queue")
                queue = gr.HTML(padding=False, elem_classes="applicant-table")
                with gr.Row(elem_classes="queue-pager"):
                    summary = gr.HTML(padding=False, min_width=175, scale=1)
                    with gr.Row(elem_classes="pager-controls"):
                        previous = button("Previous", interactive=False)
                        page_number = gr.Radio(["1"], value="1", label="Page", show_label=False,
                                               container=False, interactive=True, min_width=0, scale=0,
                                               elem_classes="page-numbers")
                        following = button("Next", interactive=False)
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
            with gr.Row(elem_classes=["split", "analysis-layout"]):
                with gr.Column(scale=2, elem_classes="section-card"):
                    section("Applicant profile")
                    evidence, download = review_controls()
                with gr.Column(scale=1, elem_classes="stack"):
                    with gr.Column(elem_classes="section-card"):
                        section("AI screening recommendation")
                        result = gr.HTML(screening(None), padding=False)
                        run_screening = button("Run screening", primary=True)
                        screen_notice = gr.Markdown(elem_classes="feedback")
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
    add.click(hr_only(save_job), [title, department, description, requirements], job_notice,
              api_name="create_job").success(hr_only(render_jobs), outputs=job_list, show_progress="hidden")
    reload_jobs.click(hr_only(render_jobs), outputs=job_list, show_progress="hidden")

    filters = [search, job_filter, ai_filter, hr_filter, applicant_choice]
    queue_inputs = [*filters, page_number]
    queue_outputs = [job_filter, queue, applicant_choice, summary, page_number, previous, following]
    gr.on([search.change, job_filter.input, ai_filter.input, hr_filter.input],
          hr_only(load_queue), filters, queue_outputs, show_progress="hidden", trigger_mode="always_last")
    gr.on([refresh_queue.click, page_number.input], hr_only(load_queue), queue_inputs, queue_outputs,
          show_progress="hidden")
    for control, step in ((previous, -1), (following, 1)):
        def move_page(query, job, label, status, selected, current, delta=step):
            return load_queue(query, job, label, status, selected, int(current or 1) + delta)

        control.click(hr_only(move_page), queue_inputs, queue_outputs, show_progress="hidden")
    applicant_choice.change(hr_only(profile), applicant_choice, [queue_profile, queue_resume, queue_status],
                            show_progress="hidden")
    queue_save.click(hr_only(save_status), [applicant_choice, queue_status], queue_notice,
                     api_name="update_hr_status").success(hr_only(load_queue), queue_inputs, queue_outputs,
                                                          show_progress="hidden")

    def choose_analysis(selected):
        return options(choices(applications()), selected), "AI Resume Analysis"

    open_analysis.click(hr_only(choose_analysis), applicant_choice, [analysis_choice, nav], show_progress="hidden")
    refresh_analysis.click(hr_only(lambda value: options(choices(applications()), value)),
                           analysis_choice, analysis_choice, show_progress="hidden")
    analysis_choice.change(hr_only(profile), analysis_choice, [evidence, download, analysis_status], show_progress="hidden")
    analysis_choice.change(hr_only(screening), analysis_choice, result, show_progress="full",
                           trigger_mode="always_last")
    run_screening.click(hr_only(screen_selected), analysis_choice, screen_notice,
                        api_name="screen_application").success(
        hr_only(screening), analysis_choice, result, show_progress="hidden")
    analysis_save.click(hr_only(save_status), [analysis_choice, analysis_status], analysis_notice)

    edit_interview.click(lambda: gr.update(visible=True), outputs=interview_form, queue=False)
    close_form.click(lambda: gr.update(visible=False), outputs=interview_form, queue=False)
    interview_inputs = [interview_choice, status_choice, date, instructions]
    interview_outputs = [pipeline, schedule, shortlisted, interview_choice]
    interview_choice.change(hr_only(interview_fields), interview_choice, [status_choice, date, instructions],
                            show_progress="hidden")
    refresh_interviews.click(hr_only(interview_data), interview_choice, interview_outputs, show_progress="hidden")
    schedule_button.click(hr_only(save_schedule), interview_inputs,
                          [interview_notice, *interview_outputs, status_choice, date, instructions],
                          api_name="save_interview")

    def refresh_page(page, workspace, query, job, fit, status, selected, current, for_analysis, for_interview,
                     request: gr.Request):
        updates = [gr.skip() for _ in range(9 + len(queue_outputs))]
        if workspace != "HR" or not authorized(request.request):
            return updates
        if page == "Dashboard":
            updates[:3] = dashboard_data()
        elif page == "Applicants":
            updates[9:] = load_queue(query, job, fit, status, selected, current)
        elif page == "AI Resume Analysis":
            updates[3] = options(choices(applications()), for_analysis)
        elif page == "Interviews":
            updates[4:8] = interview_data(for_interview)
        elif page == "Job Openings":
            updates[8] = render_jobs()
        return updates

    gr.on([nav.change, role.change], refresh_page,
          [nav, role, *queue_inputs, analysis_choice, interview_choice],
          [metrics, latest, labels, analysis_choice, *interview_outputs, job_list, *queue_outputs],
          show_progress="hidden")
