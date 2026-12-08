"""ResumeIQ MVP: one Gradio app with applicant/HR development views."""
import gradio as gr
from database.db import initialize
from applicant.portal import build as build_applicant
from hr.portal import build as build_hr

initialize()

CSS = '''
.gradio-container {max-width: 1160px !important; margin:auto !important;}
#hero {border-radius:18px; padding:24px 28px; background:linear-gradient(110deg,#112640,#255dd1);color:white;}
#hero h1, #hero p {color:white !important;}
'''

with gr.Blocks(title='ResumeIQ | Recruitment Intelligence') as app:
    with gr.Column(elem_id='hero'):
        gr.Markdown('# ResumeIQ')
        gr.Markdown('**AI-Assisted Resume–Job Fit Screening and Recommendation System**')
        gr.Markdown('**Development build** · One application · Shared SQLite database · Model D not connected yet')
    with gr.Tabs():
        with gr.Tab('Applicant View'):
            build_applicant()
        with gr.Tab('HR View'):
            build_hr()
    gr.Markdown('> **Security reminder:** These tabs are a temporary development switcher, not role-based access control. Do not publish or use real personal resumes until proper login and server-side permissions are implemented.')

if __name__=='__main__':
    app.launch(server_name='127.0.0.1',inbrowser=False,css=CSS,theme=gr.themes.Soft(primary_hue='blue'))
