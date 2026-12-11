"""Local HR access and private resume downloads."""
import os
from hashlib import sha256
from hmac import compare_digest, digest
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from time import time

import gradio as gr
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from database.db import get_application

COOKIE = "resumeiq_hr"
SESSION_SECONDS = 8 * 60 * 60
SESSION_KEY = token_bytes(32)


def signature(payload):
    return digest(SESSION_KEY, payload.encode("ascii"), sha256).hex()


def authorized(request):
    if request is None:
        return False
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        return False
    try:
        payload, mac = request.cookies.get(COOKIE, "").rsplit(".", 1)
        expires, _ = payload.split(".", 1)
        return int(expires) > time() and compare_digest(signature(payload), mac)
    except (TypeError, ValueError):
        return False


def hr_only(callback):
    def guarded(request: gr.Request, *args):
        if request is None or not authorized(request.request):
            raise gr.Error("Sign in to the HR workspace to continue.")
        return callback(*args)

    guarded.__name__ = callback.__name__
    return guarded


def resume_source(record, upload_dir):
    source = Path(record["resume_path"]).resolve()
    if source.is_relative_to(upload_dir.resolve()) and source.is_file() and source.suffix.lower() in (".pdf", ".docx"):
        return source
    return None


def install_routes(server: FastAPI, upload_dir: Path):
    @server.middleware("http")
    async def block_generic_file_downloads(request, call_next):
        if request.url.path.startswith(("/gradio_api/file=", "/gradio_api/file/", "/file=", "/file/")):
            return Response(status_code=404)
        return await call_next(request)

    @server.post("/hr/sign-in")
    def sign_in(request: Request, password: str = Form()):
        configured = os.environ.get("RESUMEIQ_HR_PASSWORD", "")
        origin = request.headers.get("origin")
        if not configured or (origin and origin != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "Local HR sign-in is unavailable.")
        if not compare_digest(configured.encode("utf-8"), password.encode("utf-8")):
            raise HTTPException(403, "Incorrect HR password.")
        payload = f"{int(time()) + SESSION_SECONDS}.{token_urlsafe(24)}"
        response = RedirectResponse(url="/", status_code=303)
        response.set_cookie(COOKIE, f"{payload}.{signature(payload)}", httponly=True,
                            samesite="strict", max_age=SESSION_SECONDS)
        return response

    @server.post("/hr/sign-out")
    def sign_out():
        response = RedirectResponse(url="/", status_code=303)
        response.delete_cookie(COOKIE)
        return response

    @server.get("/hr/resumes/{application_id}")
    def download_resume(application_id: int, request: Request):
        if not authorized(request):
            raise HTTPException(403, "HR sign-in required.")
        record = get_application(application_id)
        source = resume_source(record, upload_dir) if record else None
        if source is None:
            raise HTTPException(404, "Resume unavailable.")
        return FileResponse(source, filename=Path(record["resume_filename"]).name,
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
