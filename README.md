# ResumeIQ — Gradio MVP (single application)

This is a functional **development-only** starter with one Gradio app and one SQLite database. Applicant and HR are two views of the same application; **they are not protected by authentication yet**.

## Quick start on Windows / VS Code

1. Extract this ZIP. Copy `app.py`, `applicant`, `hr`, `ml`, `database`, `requirements.txt`, and optionally `README.md` into `C:\Users\Althia Grace\ResumeIQ`.
2. Keep your existing `.venv`; do **not** replace it.
3. From the VS Code terminal in the ResumeIQ folder, run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

4. Open `http://127.0.0.1:7860`.

## Try the end-to-end workflow

1. HR View → Manage Jobs → create a vacancy.
2. Applicant View → Apply for Job → Refresh job choices → select the vacancy → enter name and email → upload a **text-based** PDF/DOCX → Submit application.
3. HR View → Applicants & HR Review → Refresh applications → select the applicant → view the extracted text → set **Under Review** or **Interview Invited** → Save HR decision.
4. Applicant View → My Applications → enter the same email → View my applications.

Jobs, applications, resume text, and HR statuses persist in `database/resumeiq.db`; uploaded original files persist in `uploads/`.

## AI status

No fake AI predictions: the SVM screening feature is **not yet connected**. Once your Colab Model D export passes parity checks, implement the inference adapter in `ml/inference.py`, and connect it to the HR screening workflow.

## Security — important

- **Never deploy this prototype publicly or enter real sensitive resumes.** HR and applicant tabs are visible to everyone. Applicant lookup by email is unprotected.
- Uploaded documents and extracted data are stored locally and are not encrypted; treat them as sensitive.
- For production, implement login, server-side role checks, private file access, data retention, consent/privacy notices, and safe error handling.
- No automatic accept/reject actions based on SVM labels; HR statuses are manual.
- Do not upload `.venv`, `uploads/`, `database/resumeiq.db`, or `ml/model_files/` to a public Git repo.
