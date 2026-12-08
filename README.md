# ResumeIQ — Gradio recruitment workspace

This is a functional **development-only** starter with one Gradio app and one SQLite database. Applicant and HR are two views of the same application; **they are not protected by authentication yet**.

## Quick start on Windows / VS Code

Use the existing Python 3.12 virtual environment. From the VS Code terminal in the ResumeIQ folder, run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:7860`. Use **Development workspace** in the sidebar to switch roles.

## Try the end-to-end workflow

1. In **HR → Job Openings**, complete the four job fields and select **Create vacancy**. The vacancy opens immediately.
2. In **Applicant → Browse Jobs**, find the vacancy and select **View & apply**. Enter a name and email, upload a text-based PDF or DOCX, then submit the application.
3. In **HR → Applicants**, find the application, review the extracted text, and use **Save HR status** to shortlist or invite the applicant. **AI Resume Analysis** displays the model connection and independent human review controls.
4. In **HR → Interviews**, select **Schedule interview**, choose a shortlisted or invited applicant, and save a status, time in Asia/Manila, and applicant-facing instructions.
5. In **Applicant → My Applications** or **Interviews**, enter the same email and refresh. Interview invitations and HR instructions appear in the portal.

Jobs, applications, resume text, HR statuses, and interview details persist in `database/resumeiq.db`. Uploaded originals persist in `uploads/`. Initialization adds the interview table to existing databases. Earlier applications marked **Interview Invited** appear as **Requested** until HR saves interview details.

## AI status

No fake AI predictions: the SVM screening feature is **not yet connected**. Once your Colab Model D export passes parity checks, implement the inference adapter in `ml/inference.py`, and connect it to the HR screening workflow.

## Security — important

- **Never deploy this prototype publicly or enter real sensitive resumes.** HR and applicant tabs are visible to everyone. Applicant lookup by email is unprotected.
- Uploaded documents and extracted data are stored locally and are not encrypted; treat them as sensitive.
- For production, implement login, server-side role checks, private file access, data retention, consent/privacy notices, and safe error handling.
- No automatic accept/reject actions based on SVM labels; HR statuses are manual.
- Do not upload `.venv`, `uploads/`, `database/resumeiq.db`, or `ml/model_files/` to a public Git repo.
