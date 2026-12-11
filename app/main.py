import asyncio
import csv
import io
import json
import logging
import os
import platform
import shutil
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.calendar_sync import fetch_upcoming_interview_jobs
from app.config import get_templates_dir, settings
from app.emailer import send_candidate_report_email
from app.models import (
    CandidateProfile,
    CandidateStrength,
    CommunicationAssessment,
    InterviewJob,
    JDRequirementEvaluation,
    JobStatus,
)
from app.pipeline import (
    process_audio_and_email,
    resend_job_email,
    retry_job_profiling,
    run_meet_bot_job,
)
from app.resume_parser import extract_resume_text
from app.storage import storage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

TEMPLATES_DIR = get_templates_dir()
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

scheduler = AsyncIOScheduler()
scheduled_job_ids: set[str] = set()


def _schedule_meet_job(job: InterviewJob) -> None:
    if job.id in scheduled_job_ids or not job.meet_url or not job.scheduled_start:
        return

    now = datetime.now(timezone.utc)
    start_dt = job.scheduled_start
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)

    run_at = start_dt - timedelta(seconds=settings.join_early_seconds)
    if run_at < now:
        run_at = now + timedelta(seconds=2)

    scheduler.add_job(
        run_meet_bot_job,
        trigger="date",
        run_date=run_at,
        args=[job.id],
        id=f"meet_{job.id}",
        replace_existing=True,
    )
    scheduled_job_ids.add(job.id)
    logger.info("Armed auto-join timer for %s at %s", job.id, run_at.isoformat())


async def poll_calendar_task() -> None:
    if not settings.calendar_sync_enabled:
        return
    try:
        new_jobs = await asyncio.to_thread(fetch_upcoming_interview_jobs)
        for job in new_jobs:
            _schedule_meet_job(job)
    except Exception as exc:
        logger.warning("Calendar sync poll error: %s", exc)


def _save_optional_resume(job_id: str, resume_file: Optional[UploadFile]) -> tuple[Optional[str], Optional[str]]:
    if not resume_file or not resume_file.filename:
        return None, None
    resumes_dir = Path(settings.data_dir) / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(resume_file.filename).suffix or ".pdf"
    dest = resumes_dir / f"{job_id}_cv{suffix}"
    with dest.open("wb") as out:
        shutil.copyfileobj(resume_file.file, out)
    extracted = extract_resume_text(str(dest))
    return str(dest), extracted or None


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.ensure_directories()
    for job in storage.list_jobs(limit=100):
        if job.status == JobStatus.SCHEDULED and job.meet_url and job.scheduled_start:
            _schedule_meet_job(job)

    scheduler.add_job(
        poll_calendar_task,
        trigger="interval",
        seconds=max(15, settings.calendar_poll_interval_seconds),
        id="calendar_poller",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Interview Profiler Bot started on http://%s:%s", settings.host, settings.port)
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="AI Interview Profiler Bot", lifespan=lifespan)


class SettingsPayload(BaseModel):
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    bot_display_name: Optional[str] = None
    bot_background_mode: Optional[bool] = None
    max_meeting_duration_minutes: Optional[int] = None
    join_early_seconds: Optional[int] = None
    empty_room_timeout_seconds: Optional[int] = None
    calendar_sync_enabled: Optional[bool] = None
    google_calendar_id: Optional[str] = None
    calendar_trigger_keywords: Optional[str] = None
    calendar_poll_interval_seconds: Optional[int] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_use_tls: Optional[bool] = None
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None
    email_from: Optional[str] = None
    email_recipients: Optional[str] = None
    transcript_style: Optional[str] = None
    report_language: Optional[str] = None


def _get_claude_desktop_config_path() -> Path:
    system = platform.system().lower()
    if system == "windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "Claude" / "claude_desktop_config.json"
    if system == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def _build_mcp_server_entry() -> Dict[str, Any]:
    if getattr(sys, "frozen", False):
        return {
            "command": str(Path(sys.executable).resolve()),
            "args": ["--mcp"],
        }
    desktop_script = str((Path(__file__).resolve().parent.parent / "desktop.py").resolve())
    return {
        "command": str(Path(sys.executable).resolve()),
        "args": [desktop_script, "--mcp"],
    }


def _is_claude_mcp_connected() -> bool:
    cfg_path = _get_claude_desktop_config_path()
    if not cfg_path.exists():
        return False
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return "interview-profiler" in data.get("mcpServers", {})
    except Exception:
        return False


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    jobs = storage.list_jobs(limit=100)
    jds = storage.list_jds()
    leaderboard = sorted(
        [j for j in jobs if j.profile is not None],
        key=lambda j: j.profile.overall_fit_score if j.profile else 0,
        reverse=True,
    )
    calendar_connected = Path(settings.google_token_file).exists()
    calendar_creds_uploaded = Path(settings.google_credentials_file).exists()
    meet_signed_in = Path(settings.meet_storage_state_file).exists()
    claude_mcp_connected = _is_claude_mcp_connected()
    claude_mcp_snippet = json.dumps(
        {"mcpServers": {"interview-profiler": _build_mcp_server_entry()}},
        indent=2,
    )
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "jobs": jobs,
            "leaderboard": leaderboard,
            "jds": jds,
            "settings": settings,
            "calendar_connected": calendar_connected,
            "calendar_creds_uploaded": calendar_creds_uploaded,
            "meet_signed_in": meet_signed_in,
            "claude_mcp_connected": claude_mcp_connected,
            "claude_mcp_snippet": claude_mcp_snippet,
        },
    )


@app.post("/api/jds")
async def create_or_update_jd(name: str = Form(...), content: str = Form(...)):
    saved_name = storage.save_jd(name, content)
    return {"status": "ok", "name": saved_name}


@app.delete("/api/jds/{jd_name}")
async def delete_jd(jd_name: str):
    for ext in (".md", ".txt"):
        candidate = Path(settings.jds_dir) / f"{jd_name}{ext}"
        if candidate.exists():
            candidate.unlink()
            return {"status": "deleted"}
    raise HTTPException(status_code=404, detail="JD not found")


@app.post("/api/join-now")
async def join_meet_now(
    background_tasks: BackgroundTasks,
    candidate_name: str = Form(...),
    role_title: str = Form(...),
    meet_url: str = Form(...),
    jd_name: str = Form(...),
    recipients: str = Form(""),
    interviewer_notes: str = Form(""),
    resume_file: Optional[UploadFile] = File(None),
):
    jd_text = storage.get_jd(jd_name)
    if not jd_text:
        raise HTTPException(status_code=400, detail=f"JD '{jd_name}' not found.")

    job_id = f"job_{uuid.uuid4().hex[:10]}"
    resume_path, resume_text = _save_optional_resume(job_id, resume_file)

    recipient_list = [r.strip() for r in recipients.split(",") if r.strip()] or settings.default_email_recipients
    job = InterviewJob(
        id=job_id,
        title=role_title,
        candidate_name=candidate_name,
        meet_url=meet_url.strip(),
        jd_name=jd_name,
        jd_text=jd_text,
        resume_path=resume_path,
        resume_text=resume_text,
        interviewer_notes=interviewer_notes.strip() or None,
        recipients=recipient_list,
        scheduled_start=datetime.now(timezone.utc),
        status=JobStatus.JOINING,
    )
    storage.save_job(job)
    background_tasks.add_task(run_meet_bot_job, job.id)
    return {"status": "started", "job_id": job.id}


@app.post("/api/upload-audio")
async def upload_audio_interview(
    background_tasks: BackgroundTasks,
    candidate_name: str = Form(...),
    role_title: str = Form(...),
    jd_name: str = Form(...),
    recipients: str = Form(""),
    interviewer_notes: str = Form(""),
    audio_file: UploadFile = File(...),
    resume_file: Optional[UploadFile] = File(None),
):
    jd_text = storage.get_jd(jd_name)
    if not jd_text:
        raise HTTPException(status_code=400, detail=f"JD '{jd_name}' not found.")

    job_id = f"job_{uuid.uuid4().hex[:10]}"
    suffix = Path(audio_file.filename or "recording.mp3").suffix or ".mp3"
    dest_path = Path(settings.recordings_dir) / f"{job_id}{suffix}"
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    with dest_path.open("wb") as out:
        shutil.copyfileobj(audio_file.file, out)

    resume_path, resume_text = _save_optional_resume(job_id, resume_file)
    recipient_list = [r.strip() for r in recipients.split(",") if r.strip()] or settings.default_email_recipients
    job = InterviewJob(
        id=job_id,
        title=role_title,
        candidate_name=candidate_name,
        jd_name=jd_name,
        jd_text=jd_text,
        resume_path=resume_path,
        resume_text=resume_text,
        interviewer_notes=interviewer_notes.strip() or None,
        recipients=recipient_list,
        audio_path=str(dest_path),
        status=JobStatus.TRANSCRIBING,
    )
    storage.save_job(job)
    background_tasks.add_task(process_audio_and_email, job.id, str(dest_path))
    return {"status": "processing", "job_id": job.id}


@app.post("/api/jobs/{job_id}/retry")
async def retry_job_endpoint(job_id: str, background_tasks: BackgroundTasks):
    job = storage.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if not job.audio_path or not Path(job.audio_path).exists():
        raise HTTPException(status_code=400, detail="No saved audio recording available to retry.")
    background_tasks.add_task(retry_job_profiling, job_id)
    return {"status": "retrying", "job_id": job_id}


@app.post("/api/jobs/{job_id}/resend-email")
async def resend_email_endpoint(job_id: str):
    try:
        sent = await resend_job_email(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not sent:
        raise HTTPException(
            status_code=400,
            detail="SMTP credentials or recipients are not configured.",
        )
    return {"status": "sent", "job_id": job_id}


@app.get("/api/jobs")
async def list_jobs_api():
    return [j.model_dump() for j in storage.list_jobs(limit=100)]


@app.get("/api/export/csv")
async def export_candidates_csv(jd_name: Optional[str] = Query(None)):
    jobs = storage.list_jobs(limit=500)
    profiled = [
        j
        for j in jobs
        if j.profile is not None and (not jd_name or j.jd_name == jd_name)
    ]
    profiled.sort(key=lambda j: j.profile.overall_fit_score if j.profile else 0, reverse=True)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Candidate Name",
            "Role Title",
            "JD Name",
            "Overall JD Fit (%)",
            "Hiring Recommendation",
            "Clarity Score (%)",
            "Confidence Score (%)",
            "Top Strengths",
            "Key Gaps",
            "CV Discrepancies",
            "Red Flags",
            "Executive Summary",
            "Interview Date (UTC)",
        ]
    )
    for job in profiled:
        p = job.profile
        assert p is not None
        writer.writerow(
            [
                p.candidate_name,
                p.role_title,
                job.jd_name,
                p.overall_fit_score,
                p.hiring_recommendation,
                p.communication_assessment.clarity_score,
                p.communication_assessment.confidence_score,
                " | ".join(s.title for s in p.strengths),
                " | ".join(f"{g.title} ({g.severity})" for g in p.weaknesses_and_gaps),
                " | ".join(p.cv_discrepancies),
                " | ".join(p.red_flags),
                p.executive_summary,
                job.created_at.strftime("%Y-%m-%d %H:%M"),
            ]
        )

    csv_bytes = output.getvalue().encode("utf-8-sig")  # UTF-8 BOM for clean Excel opening
    filename = f"candidates_{jd_name or 'all'}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/reports/{job_id}", response_class=HTMLResponse)
async def view_report(job_id: str):
    job = storage.get_job(job_id)
    if not job or not job.report_path or not Path(job.report_path).exists():
        raise HTTPException(status_code=404, detail="Report not found yet.")
    return HTMLResponse(Path(job.report_path).read_text(encoding="utf-8"))


@app.get("/transcripts/{job_id}", response_class=PlainTextResponse)
async def view_transcript(job_id: str):
    job = storage.get_job(job_id)
    if not job or not job.transcript_path or not Path(job.transcript_path).exists():
        raise HTTPException(status_code=404, detail="Transcript not found yet.")
    return PlainTextResponse(Path(job.transcript_path).read_text(encoding="utf-8"))


@app.get("/diagnostics/{job_id}")
async def view_diagnostic_screenshot(job_id: str):
    job = storage.get_job(job_id)
    if (
        not job
        or not job.diagnostic_screenshot_path
        or not Path(job.diagnostic_screenshot_path).exists()
    ):
        raise HTTPException(status_code=404, detail="No diagnostic screenshot available.")
    return FileResponse(job.diagnostic_screenshot_path, media_type="image/png")


@app.post("/api/settings")
async def update_settings_api(payload: SettingsPayload):
    updates: Dict[str, Any] = payload.model_dump(exclude_none=True)
    for secret_key in ("gemini_api_key", "smtp_password"):
        if updates.get(secret_key) == "":
            updates.pop(secret_key, None)
    settings.save_ui_overrides(updates)
    return {"status": "saved"}


@app.post("/api/calendar/sync-now")
async def sync_calendar_now():
    new_jobs = await asyncio.to_thread(fetch_upcoming_interview_jobs)
    for job in new_jobs:
        _schedule_meet_job(job)
    return {"status": "ok", "newly_scheduled": len(new_jobs)}


@app.post("/api/calendar/upload-credentials")
async def upload_calendar_credentials(creds_file: UploadFile = File(...)):
    target = Path(settings.google_credentials_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    content = await creds_file.read()
    target.write_bytes(content)
    return {"status": "uploaded", "path": str(target)}


@app.post("/api/calendar/connect")
async def connect_google_calendar():
    creds_path = Path(settings.google_credentials_file)
    if not creds_path.exists():
        raise HTTPException(
            status_code=400,
            detail="Please upload google_credentials.json first.",
        )

    def _run_oauth():
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_secrets_file(
            str(creds_path), ["https://www.googleapis.com/auth/calendar.readonly"]
        )
        creds = flow.run_local_server(port=0)
        token_path = Path(settings.google_token_file)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    await asyncio.to_thread(_run_oauth)
    return {"status": "connected"}


@app.post("/api/meet/login")
async def trigger_meet_login(background_tasks: BackgroundTasks):
    """Launches a browser window so the client can sign into their Google Meet bot account."""
    async def _open_login():
        from playwright.async_api import async_playwright

        state_file = Path(settings.meet_storage_state_file)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False)
            context = await browser.new_context()
            page = await context.new_page()
            await page.goto("https://meet.google.com/")
            for _ in range(90):
                await asyncio.sleep(2)
                if "meet.google.com" in page.url and "accounts.google.com" not in page.url:
                    try:
                        if await page.get_by_text("New meeting").is_visible(timeout=500):
                            await context.storage_state(path=str(state_file))
                            logger.info("Saved Google Meet auth state to %s", state_file)
                            break
                    except Exception:
                        pass
            await context.close()
            await browser.close()

    background_tasks.add_task(_open_login)
    return {"status": "browser_opened"}


@app.post("/api/email/test")
async def send_test_email():
    sample_profile = CandidateProfile(
        candidate_name="Test Candidate (Sample)",
        role_title="Senior Backend Engineer",
        overall_fit_score=84,
        hiring_recommendation="Hire",
        executive_summary="This is a test report sent from your self-hosted AI Interview Profiler desktop app to verify SMTP email delivery.",
        strengths=[
            CandidateStrength(
                title="Strong Python & API Design",
                detail="Clearly explained FastAPI architecture and database indexing strategies.",
                evidence_quote="Humne PostgreSQL queries ko composite indexes se 10x fast kiya.",
            )
        ],
        weaknesses_and_gaps=[],
        jd_requirements_matrix=[
            JDRequirementEvaluation(
                requirement="4+ years Backend Engineering",
                status="Met",
                score=90,
                notes="Demonstrated solid production experience.",
            )
        ],
        communication_assessment=CommunicationAssessment(
            clarity_score=88,
            confidence_score=85,
            language_notes="Clear bilingual Urdu/English technical communication.",
        ),
        cv_verified_claims=["Confirmed 5 years of production Python & PostgreSQL experience."],
        cv_discrepancies=[],
        red_flags=[],
        suggested_followup_questions=["Walk through a production outage you resolved."],
    )
    sent = await send_candidate_report_email(
        profile=sample_profile,
        jd_name="sample_backend_engineer",
        transcript_text="[00:00] Interviewer: Assalam-o-Alaikum, apne experience ke baare mein batayein.\n[00:05] Candidate: Walaikum Assalam, maine 5 saal backend engineering pe kaam kiya hai.",
    )
    if not sent:
        raise HTTPException(
            status_code=400,
            detail="SMTP credentials or recipients are missing. Save your email settings first.",
        )
    return {"status": "sent"}


@app.get("/api/claude/mcp-config")
async def get_claude_mcp_config():
    return {
        "connected": _is_claude_mcp_connected(),
        "config_path": str(_get_claude_desktop_config_path()),
        "mcp_entry": {"mcpServers": {"interview-profiler": _build_mcp_server_entry()}},
    }


@app.post("/api/claude/connect-mcp")
async def connect_claude_desktop_mcp():
    cfg_path = _get_claude_desktop_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {}
    if cfg_path.exists():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if "mcpServers" not in data or not isinstance(data["mcpServers"], dict):
        data["mcpServers"] = {}
    data["mcpServers"]["interview-profiler"] = _build_mcp_server_entry()
    cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    logger.info("Registered interview-profiler MCP server in %s", cfg_path)
    return {"status": "connected", "config_path": str(cfg_path)}
