"""
Full-Control MCP (Model Context Protocol) Server for AI Interview Profiler.

Allows Claude Desktop, Claude Code, and any MCP-compatible client to control
every feature of AI Interview Profiler directly from chat:
- List, search, inspect, and compare candidates & Urdu/English transcripts
- Manage Job Descriptions & weighted evaluation rubrics (list, save, delete)
- Trigger Google Calendar sync, launch the Meet bot, or profile a local audio file
- Retry failed profiling jobs and resend candidate report emails
- Inspect & update app settings and export candidate leaderboards to CSV
"""

import asyncio
import csv
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore

from app.calendar_sync import fetch_upcoming_interview_jobs
from app.config import settings
from app.models import InterviewJob, JobStatus
from app.pipeline import (
    process_audio_and_email,
    resend_job_email,
    retry_job_profiling,
    run_meet_bot_job,
)
from app.resume_parser import extract_resume_text
from app.storage import storage

mcp = MCPServer("interview-profiler")


# =====================================================================
# 1. CANDIDATE INTELLIGENCE, TRANSCRIPTS & LEADERBOARD
# =====================================================================

@mcp.tool()
def list_interviews(
    jd_name: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
) -> str:
    """
    List interviews stored in AI Interview Profiler.
    Optionally filter by jd_name (e.g., 'sample_backend_engineer') or status ('completed', 'scheduled', 'failed').
    """
    jobs = storage.list_jobs(limit=limit)
    results = []
    for job in jobs:
        if jd_name and job.jd_name.lower() != jd_name.lower():
            continue
        if status and job.status.value.lower() != status.lower():
            continue
        results.append(
            {
                "job_id": job.id,
                "candidate_name": job.candidate_name,
                "role_title": job.title,
                "jd_name": job.jd_name,
                "status": job.status.value,
                "overall_fit_score": job.profile.overall_fit_score if job.profile else None,
                "hiring_recommendation": job.profile.hiring_recommendation if job.profile else None,
                "has_cv": bool(job.resume_text),
                "has_transcript": bool(job.transcript_path and Path(job.transcript_path).exists()),
                "error_message": job.error_message,
                "created_at": job.created_at.isoformat(),
            }
        )
    return json.dumps({"count": len(results), "interviews": results}, indent=2)


@mcp.tool()
def get_candidate_profile(job_id: str) -> str:
    """
    Get the full structured Candidate Profile for a specific interview job_id,
    including JD fit score, strengths with quotes, gaps, JD matrix, CV cross-check,
    red flags, and suggested follow-up questions.
    """
    job = storage.get_job(job_id)
    if not job:
        return json.dumps({"error": f"Interview job '{job_id}' not found."})
    if not job.profile:
        return json.dumps(
            {
                "job_id": job.id,
                "candidate_name": job.candidate_name,
                "status": job.status.value,
                "error": "Candidate profile has not been generated yet.",
            }
        )
    return json.dumps(
        {
            "job_id": job.id,
            "jd_name": job.jd_name,
            "interviewer_notes": job.interviewer_notes,
            "profile": job.profile.model_dump(),
        },
        indent=2,
    )


@mcp.tool()
def get_interview_transcript(job_id: str) -> str:
    """Retrieve the full speaker-diarized Urdu/English transcript for a given interview job_id."""
    job = storage.get_job(job_id)
    if not job:
        return f"Error: Interview job '{job_id}' not found."
    if not job.transcript_path or not Path(job.transcript_path).exists():
        return f"No transcript available yet for '{job_id}' (status: {job.status.value})."
    return Path(job.transcript_path).read_text(encoding="utf-8")


@mcp.tool()
def compare_candidates(jd_name: Optional[str] = None) -> str:
    """
    Rank and compare all profiled candidates side-by-side by weighted JD Fit Score.
    Optionally filter to a specific jd_name.
    """
    jobs = storage.list_jobs(limit=200)
    profiled = [
        j
        for j in jobs
        if j.profile is not None and (not jd_name or j.jd_name.lower() == jd_name.lower())
    ]
    profiled.sort(
        key=lambda j: j.profile.overall_fit_score if j.profile else 0,
        reverse=True,
    )

    ranked = []
    for idx, job in enumerate(profiled, start=1):
        p = job.profile
        assert p is not None
        ranked.append(
            {
                "rank": idx,
                "job_id": job.id,
                "candidate_name": p.candidate_name,
                "role_title": p.role_title,
                "jd_name": job.jd_name,
                "overall_fit_score": p.overall_fit_score,
                "hiring_recommendation": p.hiring_recommendation,
                "top_strengths": [s.title for s in p.strengths[:3]],
                "key_gaps": [f"{g.title} ({g.severity})" for g in p.weaknesses_and_gaps[:3]],
                "cv_discrepancies": p.cv_discrepancies,
                "red_flags": p.red_flags,
                "executive_summary": p.executive_summary,
            }
        )
    return json.dumps(
        {"jd_filter": jd_name or "all", "total_candidates": len(ranked), "leaderboard": ranked},
        indent=2,
    )


@mcp.tool()
def search_transcripts(query: str) -> str:
    """
    Search across all saved Urdu/English interview transcripts for a keyword or phrase
    (e.g., 'PostgreSQL', 'Docker', 'salary', 'Kubernetes').
    """
    needle = query.strip().lower()
    if not needle:
        return json.dumps({"error": "Query cannot be empty."})

    matches = []
    for job in storage.list_jobs(limit=200):
        if not job.transcript_path or not Path(job.transcript_path).exists():
            continue
        lines = Path(job.transcript_path).read_text(encoding="utf-8").splitlines()
        hit_lines = [line for line in lines if needle in line.lower()]
        if hit_lines:
            matches.append(
                {
                    "job_id": job.id,
                    "candidate_name": job.candidate_name,
                    "jd_name": job.jd_name,
                    "match_count": len(hit_lines),
                    "excerpts": hit_lines[:8],
                }
            )
    return json.dumps({"query": query, "matching_interviews": matches}, indent=2)


@mcp.tool()
def export_leaderboard_csv(
    jd_name: Optional[str] = None,
    output_path: Optional[str] = None,
) -> str:
    """Export the ranked candidate comparison leaderboard to an Excel-ready CSV file."""
    jobs = storage.list_jobs(limit=500)
    profiled = [
        j
        for j in jobs
        if j.profile is not None and (not jd_name or j.jd_name.lower() == jd_name.lower())
    ]
    profiled.sort(key=lambda j: j.profile.overall_fit_score if j.profile else 0, reverse=True)

    target = Path(output_path) if output_path else Path(settings.reports_dir) / f"candidates_{jd_name or 'all'}.csv"
    target.parent.mkdir(parents=True, exist_ok=True)

    with target.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "Candidate Name",
                "Role Title",
                "JD Name",
                "Overall JD Fit (%)",
                "Hiring Recommendation",
                "Top Strengths",
                "Key Gaps",
                "CV Discrepancies",
                "Red Flags",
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
                    " | ".join(s.title for s in p.strengths),
                    " | ".join(f"{g.title} ({g.severity})" for g in p.weaknesses_and_gaps),
                    " | ".join(p.cv_discrepancies),
                    " | ".join(p.red_flags),
                ]
            )
    return json.dumps({"status": "exported", "rows": len(profiled), "path": str(target.resolve())}, indent=2)


# =====================================================================
# 2. JOB DESCRIPTIONS & WEIGHTED RUBRICS
# =====================================================================

@mcp.tool()
def list_job_descriptions() -> str:
    """List all saved Job Descriptions (JDs) and their evaluation rubrics."""
    jds = storage.list_jds()
    return json.dumps(
        {"count": len(jds), "jds": [{"name": k, "content": v} for k, v in jds.items()]},
        indent=2,
    )


@mcp.tool()
def save_job_description(name: str, content: str) -> str:
    """Create or update a Job Description (JD) and optional Evaluation Weights rubric."""
    saved_name = storage.save_jd(name, content)
    return json.dumps({"status": "saved", "jd_name": saved_name})


@mcp.tool()
def delete_job_description(name: str) -> str:
    """Delete a saved Job Description (JD) by short name."""
    for ext in (".md", ".txt"):
        candidate = Path(settings.jds_dir) / f"{name}{ext}"
        if candidate.exists():
            candidate.unlink()
            return json.dumps({"status": "deleted", "jd_name": name})
    return json.dumps({"error": f"JD '{name}' not found."})


# =====================================================================
# 3. LIVE BOT OPERATIONS, CALENDAR SYNC, PROFILING & EMAIL
# =====================================================================

@mcp.tool()
def sync_google_calendar_now() -> str:
    """Poll Google Calendar right now and register any upcoming Google Meet interview jobs."""
    try:
        new_jobs = fetch_upcoming_interview_jobs()
        return json.dumps(
            {
                "status": "synced",
                "newly_scheduled": len(new_jobs),
                "jobs": [
                    {
                        "job_id": j.id,
                        "candidate_name": j.candidate_name,
                        "jd_name": j.jd_name,
                        "meet_url": j.meet_url,
                        "scheduled_start": j.scheduled_start.isoformat() if j.scheduled_start else None,
                    }
                    for j in new_jobs
                ],
            },
            indent=2,
        )
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@mcp.tool()
async def join_google_meet_now(
    candidate_name: str,
    role_title: str,
    meet_url: str,
    jd_name: str,
    recipients: Optional[str] = None,
    interviewer_notes: Optional[str] = None,
    resume_path: Optional[str] = None,
) -> str:
    """
    Launch the AI Interview Profiler bot into a live Google Meet call immediately.
    Records the Urdu/English interview, profiles the candidate against the JD (+ optional CV), and emails the report.
    """
    jd_text = storage.get_jd(jd_name)
    if not jd_text:
        return json.dumps({"error": f"JD '{jd_name}' not found. Use list_job_descriptions to see valid names."})

    resume_text = extract_resume_text(resume_path) if resume_path else None
    recipient_list = (
        [r.strip() for r in recipients.split(",") if r.strip()]
        if recipients
        else settings.default_email_recipients
    )
    job = InterviewJob(
        id=f"job_{uuid.uuid4().hex[:10]}",
        title=role_title,
        candidate_name=candidate_name,
        meet_url=meet_url.strip(),
        jd_name=jd_name,
        jd_text=jd_text,
        resume_path=resume_path,
        resume_text=resume_text or None,
        interviewer_notes=interviewer_notes,
        recipients=recipient_list,
        scheduled_start=datetime.now(timezone.utc),
        status=JobStatus.JOINING,
    )
    storage.save_job(job)
    asyncio.create_task(run_meet_bot_job(job.id))
    return json.dumps(
        {
            "status": "bot_launched",
            "job_id": job.id,
            "message": f"Bot is joining {meet_url} for {candidate_name}. Use list_interviews or get_candidate_profile('{job.id}') to check progress.",
        },
        indent=2,
    )


@mcp.tool()
async def profile_audio_file(
    candidate_name: str,
    role_title: str,
    audio_path: str,
    jd_name: str,
    recipients: Optional[str] = None,
    interviewer_notes: Optional[str] = None,
    resume_path: Optional[str] = None,
) -> str:
    """
    Transcribe a local Urdu/English interview audio file (.mp3/.wav/.m4a/.webm),
    profile the candidate against the JD (+ optional CV), and email the HTML scorecard.
    """
    if not Path(audio_path).exists():
        return json.dumps({"error": f"Audio file not found: {audio_path}"})
    jd_text = storage.get_jd(jd_name)
    if not jd_text:
        return json.dumps({"error": f"JD '{jd_name}' not found."})

    resume_text = extract_resume_text(resume_path) if resume_path else None
    recipient_list = (
        [r.strip() for r in recipients.split(",") if r.strip()]
        if recipients
        else settings.default_email_recipients
    )
    job = InterviewJob(
        id=f"job_{uuid.uuid4().hex[:10]}",
        title=role_title,
        candidate_name=candidate_name,
        jd_name=jd_name,
        jd_text=jd_text,
        resume_path=resume_path,
        resume_text=resume_text or None,
        interviewer_notes=interviewer_notes,
        recipients=recipient_list,
        audio_path=audio_path,
        status=JobStatus.TRANSCRIBING,
    )
    storage.save_job(job)
    completed = await process_audio_and_email(job.id, audio_path)
    return json.dumps(
        {
            "status": completed.status.value,
            "job_id": completed.id,
            "overall_fit_score": completed.profile.overall_fit_score if completed.profile else None,
            "hiring_recommendation": completed.profile.hiring_recommendation if completed.profile else None,
            "report_path": completed.report_path,
        },
        indent=2,
    )


@mcp.tool()
async def retry_interview_profiling(job_id: str) -> str:
    """Re-run Urdu transcription/profiling/email for a job using its already-saved local audio recording."""
    try:
        completed = await retry_job_profiling(job_id)
        return json.dumps(
            {
                "status": completed.status.value,
                "job_id": completed.id,
                "overall_fit_score": completed.profile.overall_fit_score if completed.profile else None,
                "hiring_recommendation": completed.profile.hiring_recommendation if completed.profile else None,
            },
            indent=2,
        )
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@mcp.tool()
async def resend_report_email(job_id: str, recipients: Optional[str] = None) -> str:
    """Resend a completed candidate profile HTML email (optionally to comma-separated override recipients)."""
    try:
        override = [r.strip() for r in recipients.split(",") if r.strip()] if recipients else None
        sent = await resend_job_email(job_id, override_recipients=override)
        return json.dumps({"status": "sent" if sent else "not_sent", "job_id": job_id})
    except Exception as exc:
        return json.dumps({"error": str(exc)})


# =====================================================================
# 4. APP CONFIGURATION
# =====================================================================

@mcp.tool()
def get_app_settings() -> str:
    """View current non-secret AI Interview Profiler settings and connection statuses."""
    return json.dumps(
        {
            "gemini_configured": bool(settings.gemini_api_key),
            "gemini_model": settings.gemini_model,
            "transcript_style": settings.transcript_style,
            "report_language": settings.report_language,
            "bot_display_name": settings.bot_display_name,
            "bot_background_mode": settings.bot_background_mode,
            "calendar_sync_enabled": settings.calendar_sync_enabled,
            "calendar_connected": Path(settings.google_token_file).exists(),
            "calendar_trigger_keywords": settings.calendar_trigger_keywords,
            "meet_signed_in": Path(settings.meet_storage_state_file).exists(),
            "smtp_configured": bool(settings.smtp_username and settings.smtp_password),
            "smtp_host": settings.smtp_host,
            "smtp_port": settings.smtp_port,
            "email_recipients": settings.email_recipients,
        },
        indent=2,
    )


@mcp.tool()
def update_app_settings(
    gemini_model: Optional[str] = None,
    transcript_style: Optional[str] = None,
    report_language: Optional[str] = None,
    bot_display_name: Optional[str] = None,
    bot_background_mode: Optional[bool] = None,
    calendar_sync_enabled: Optional[bool] = None,
    calendar_trigger_keywords: Optional[str] = None,
    email_recipients: Optional[str] = None,
) -> str:
    """Update non-secret AI Interview Profiler settings and persist them immediately."""
    updates = {
        k: v
        for k, v in {
            "gemini_model": gemini_model,
            "transcript_style": transcript_style,
            "report_language": report_language,
            "bot_display_name": bot_display_name,
            "bot_background_mode": bot_background_mode,
            "calendar_sync_enabled": calendar_sync_enabled,
            "calendar_trigger_keywords": calendar_trigger_keywords,
            "email_recipients": email_recipients,
        }.items()
        if v is not None
    }
    if not updates:
        return json.dumps({"status": "no_changes"})
    settings.save_ui_overrides(updates)
    return json.dumps({"status": "updated", "changed_fields": list(updates.keys())}, indent=2)


def run_mcp_server() -> None:
    """Starts the MCP server over stdio for Claude Desktop / Claude Code."""
    settings.ensure_directories()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    run_mcp_server()
