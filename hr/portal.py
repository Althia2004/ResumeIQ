"""HR UI and callbacks. Development-only until real permissions are implemented."""
import gradio as gr
from database.db import add_job, all_jobs, applications, update_hr_status
from ml.inference import model_status

HR_STATUSES=['Submitted','Under Review','Interview Invited','Shortlisted','Not Selected']


def jobs_rows():
    return [[j['id'],j['title'],j['department'],j['status'],j['requirements']] for j in all_jobs()]


def applicant_rows():
    return [[a['id'],a['applicant_name'],a['email'],a['job_title'],a['hr_status'],a['ai_status']]
            for a in applications()]


def app_choices():
    return [(f"APP-{a['id']:04d} · {a['applicant_name']} — {a['job_title']}",str(a['id']))
            for a in applications()]


def save_job(title,dept,description,requirements):
    try:
        new_id=add_job(title,dept,description,requirements)
        return f'✅ Vacancy #{new_id} created. Applicant Portal → Refresh vacancies to see it.',jobs_rows()
    except Exception as exc:
        return f'⚠️ {exc}',jobs_rows()


def save_status(app_id,status):
    if not app_id:
        return '⚠️ Select an application.',applicant_rows()
    try:
        update_hr_status(app_id,status)
        return f'✅ HR status updated to **{status}**.',applicant_rows()
    except Exception as exc:
        return f'⚠️ {exc}',applicant_rows()


def resume_details(app_id):
    if not app_id:
        return 'Select an application.'
    matches=[a for a in applications() if str(a['id'])==str(app_id)]
    if not matches:
        return 'Application not found.'
    a=matches[0]
    text=a['resume_text'][:6000].replace('```','')
    return (f"### {a['applicant_name']} · {a['job_title']}\n\n"
            f"**Job requirements:** {a['requirements']}\n\n"
            f"**AI screening:** {a['ai_status']} (no prediction generated yet)\n\n"
            f"**Extracted resume text (preview):**\n\n```\n{text}\n```")


def summary():
    jobs=all_jobs(); apps=applications()
    pending=sum(a['hr_status'] in ('Submitted','Under Review') for a in apps)
    return (f"### {len([j for j in jobs if j['status']=='Open'])} open vacancies  ·  "
            f"{len(apps)} applications  ·  {pending} pending review")


def build():
    gr.Markdown('## HR Workspace')
    gr.Markdown('**Development mode:** HR actions are visible to everyone until authentication and authorization are implemented.')
    with gr.Tab('Overview'):
        metrics=gr.Markdown(summary())
        gr.Button('Refresh overview').click(summary,outputs=metrics)
        gr.Markdown('### Model integration')
        gr.Markdown('> '+model_status())
    with gr.Tab('Manage Jobs'):
        current=gr.Dataframe(headers=['ID','Job title','Department','Status','Requirements'],
                             value=jobs_rows(),interactive=False,label='All job openings')
        gr.Button('Refresh jobs').click(jobs_rows,outputs=current)
        gr.Markdown('### Create a vacancy')
        with gr.Row():
            job_title=gr.Textbox(label='Job title')
            department=gr.Textbox(label='Department')
        description=gr.Textbox(label='Job description',lines=3)
        requirements=gr.Textbox(label='Requirements',lines=3)
        add=gr.Button('Create vacancy',variant='primary')
        msg=gr.Markdown()
        add.click(save_job,inputs=[job_title,department,description,requirements],outputs=[msg,current])
    with gr.Tab('Applicants & HR Review'):
        roster=gr.Dataframe(headers=['ID','Applicant','Email','Position','HR status','AI status'],
                            value=applicant_rows(),interactive=False)
        with gr.Row():
            refresh=gr.Button('Refresh applications',variant='secondary')
        selected=gr.Dropdown(choices=app_choices(),label='Choose an application to review')
        refresh.click(lambda:(applicant_rows(),gr.update(choices=app_choices())),outputs=[roster,selected])
        preview=gr.Markdown()
        selected.change(resume_details,inputs=selected,outputs=preview)
        status=gr.Dropdown(choices=HR_STATUSES,value='Under Review',label='Manual HR status')
        update=gr.Button('Save HR decision',variant='primary')
        confirmation=gr.Markdown()
        update.click(save_status,inputs=[selected,status],outputs=[confirmation,roster])
    with gr.Tab('AI Screening'):
        gr.Markdown('### Model D — Not Connected')
        gr.Markdown(model_status())
        gr.Markdown('**Next step:** Export the fitted Model D and verify identical predictions after reloading. No simulated AI classifications will be shown.')
