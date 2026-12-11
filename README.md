# ResumeIQ — Gradio recruitment workspace

ResumeIQ runs one local Gradio app with Applicant and HR workspaces backed by SQLite. The HR workspace requires local sign-in.

## Quick start on Windows / VS Code

Use the existing Python 3.12 virtual environment. From the VS Code terminal in the ResumeIQ folder, run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:RESUMEIQ_HR_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'HR password' -AsSecureString)).Password
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:7860`. Use **Development workspace** in the sidebar to switch roles. Select **HR**, enter the local password, then select **HR** again. The Applicant workspace is available without the HR password.

## Try the end-to-end workflow

1. In **HR → Job Openings**, complete the four job fields and select **Create vacancy**. The vacancy opens immediately.
2. In **Applicant → Browse Jobs**, find the vacancy and select **View & apply**. Enter a name and email, upload a text-based PDF or DOCX, then submit the application.
3. In **HR → Applicants**, find the application, review the extracted text, and use **Save HR status** to shortlist or invite the applicant. **AI Resume Analysis** shows the saved recommendation. Select **Run screening** to retry an error or screen an earlier application.
4. In **HR → Interviews**, select **Schedule interview**, choose a shortlisted or invited applicant, and save a status, time in Asia/Manila, and applicant-facing instructions.
5. In **Applicant → My Applications** or **Interviews**, enter the same email and refresh. Interview invitations and HR instructions appear in the portal.

Jobs, applications, resume text, HR statuses, and interview details persist in `database/resumeiq.db`. Uploaded originals persist in `uploads/`. Initialization adds the interview table to existing databases. Earlier applications marked **Interview Invited** appear as **Requested** until HR saves interview details.

## Model D

Put the contents of the trusted `resumeiq_model_d` export folder in `ml/model_files/`. To cache the pinned sentence encoder and verify all eight golden predictions on CPU, run:

```powershell
.\.venv\Scripts\python.exe -B -m ml.model_d --bundle ml/model_files --verify
```

ResumeIQ loads the cached encoder and fitted artifacts on the first screening request. CPU is the default. Set `RESUMEIQ_MODEL_DEVICE=cuda` to request CUDA when the installed PyTorch build supports it.

New applications trigger Model D after the resume and application are saved. HR sees the fit label, timestamp, model version and any screening error. The additive `ai_screenings` table stores the latest attempt per application. Submissions remain available for human review if screening fails. The model was evaluated on synthetic AI-labeled data, so its recommendations remain experimental.

## Security — important

- Keep the prototype local and use fictional resumes. Applicant lookup still relies on email, and the local HR password is shared.
- Uploaded originals and extracted text are stored locally without encryption. Original downloads require the HR session.
- HR decisions are recorded separately from Model D recommendations.
- Do not upload `.venv`, `uploads/`, `database/resumeiq.db`, or `ml/model_files/` to a public Git repo.
