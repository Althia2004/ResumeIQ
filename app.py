"""ResumeIQ Gradio app with a local development role switcher."""
from pathlib import Path

import gradio as gr

from applicant import portal as applicant
from database.db import initialize
from hr import portal as hr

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
                    gr.HTML('<p class="local-note">Local preview · No sign-in</p>', padding=False)
            with gr.Column(min_width=0, elem_classes="main-area"):
                with gr.Column(elem_classes="workspace") as applicant_workspace:
                    applicant.build(dashboard, applicant_nav, role)
                with gr.Column(visible=False, elem_classes="workspace") as hr_workspace:
                    hr.build(hr_nav, role)

        def switch_role(active):
            applicant_active = active == "Applicant"
            return [gr.update(visible=visible) for visible in
                    (applicant_active, not applicant_active, applicant_active, not applicant_active)]

        role.change(switch_role, role,
                    [applicant_nav, hr_nav, applicant_workspace, hr_workspace],
                    queue=False, show_progress="hidden")
    return dashboard


initialize()
app = build_app()

if __name__ == "__main__":
    app.launch(server_name="127.0.0.1", inbrowser=False, css=CSS, theme=THEME)
