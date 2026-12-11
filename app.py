"""ResumeIQ Gradio app with a private HR workspace on the local server."""
import os
from pathlib import Path

import gradio as gr
import uvicorn
from fastapi import FastAPI

from applicant import portal as applicant
from database.db import initialize
from hr import portal as hr
from hr.access import authorized, install_routes

CSS = Path(__file__).with_name("ui.css").read_text(encoding="utf-8")
THEME = gr.themes.Soft(primary_hue="blue", neutral_hue="slate")


def build_app():
    with gr.Blocks(title="ResumeIQ | Recruitment Intelligence") as dashboard:
        with gr.Row(elem_id="resumeiq"):
            with gr.Column(scale=0, min_width=0, elem_classes="sidebar"):
                gr.HTML('<div class="brand"><span aria-hidden="true">▣</span> ResumeIQ</div>'
                        '<p class="brand-caption">Recruitment intelligence</p>', padding=False)
                applicant_nav = gr.Radio(applicant.PAGES, value=applicant.PAGES[0],
                                         label="Applicant navigation", elem_classes="portal-nav")
                hr_nav = gr.Radio(hr.PAGES, value=hr.PAGES[0], visible=False,
                                  label="HR navigation", elem_classes="portal-nav")
                with gr.Column(elem_classes="role-footer"):
                    role = gr.Radio(["Applicant", "HR"], value="Applicant",
                                    label="Development workspace", elem_classes="role-switch")
                    gr.HTML('<p class="local-note">Local preview</p>', padding=False)
                    sign_out = gr.HTML('<form action="/hr/sign-out" method="post">'
                                       '<button class="hr-sign-out">Sign out of HR</button></form>',
                                       visible=False, padding=False)
            with gr.Column(min_width=0, elem_classes="main-area"):
                with gr.Column(elem_classes="workspace") as applicant_workspace:
                    applicant.build(dashboard, applicant_nav, role)
                with gr.Column(visible=False, elem_classes="workspace") as hr_workspace:
                    hr.build(hr_nav, role)
                with gr.Column(visible=False, elem_classes="portal-page") as hr_locked:
                    with gr.Column(elem_classes="page-body"):
                        gr.HTML(
                            '<div class="section-card"><h2>HR sign-in</h2>'
                            '<p class="muted">Enter the password configured for this local workspace. '
                            'After signing in, choose HR in the sidebar.</p>'
                            '<form class="hr-sign-in" action="/hr/sign-in" method="post">'
                            '<label>HR password <input type="password" name="password" '
                            'autocomplete="current-password" required></label>'
                            '<button class="hr-submit">Sign in</button></form></div>', padding=False
                        )

        def switch_role(active, request: gr.Request):
            applicant_active = active == "Applicant"
            hr_active = not applicant_active and authorized(request.request)
            return [gr.update(visible=visible) for visible in (
                applicant_active, hr_active, applicant_active, hr_active,
                not applicant_active and not hr_active, hr_active,
            )]

        role.change(switch_role, role,
                    [applicant_nav, hr_nav, applicant_workspace, hr_workspace, hr_locked, sign_out],
                    queue=False, show_progress="hidden")
    return dashboard


initialize()
app = build_app()
PORT = int(os.environ.get("GRADIO_SERVER_PORT", "7860"))
web_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
install_routes(web_app, applicant.UPLOAD_DIR)
gr.mount_gradio_app(web_app, app, "/", server_name="127.0.0.1", server_port=PORT, css=CSS, theme=THEME,
                    blocked_paths=[str(applicant.UPLOAD_DIR)], max_file_size=applicant.MAX_BYTES,
                    run_history=False, show_error=False)

if __name__ == "__main__":
    uvicorn.run(web_app, host="127.0.0.1", port=PORT)
