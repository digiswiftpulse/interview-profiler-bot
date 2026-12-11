import asyncio
import logging
from pathlib import Path
from typing import List, Optional

from app.config import settings
from app.emailer import render_profile_html, send_candidate_report_email
from app.meet_bot import MeetRecorderBot
from app.models import InterviewJob, JobStatus
from app.profiler import profile_candidate_against_jd, transcribe_and_profile
from app.storage import storage

logger = logging.getLogger(__name__)


async def process_audio_and_email(job_id: str, audio_path: str) -> InterviewJob:
    """
    Runs the post-recording pipeline:
    1. Transcribe Urdu/English audio via Gemini (or reuse existing transcript on retry)
    2. Profile candidate strengths, CV cross-check, & weighted JD fit score
    3. Save HTML + JSON + Transcript artifacts
    4. Email the hiring team
    """
    job = storage.get_job(job_id)
    if not job:
        raise ValueError(f"Job not found: {job_id}")

    try:
        job.audio_path = audio_path
        job.error_message = None
        job.status = JobStatus.TRANSCRIBING
        storage.save_job(job)

        # Reuse transcript if already saved from a previous run
        existing_transcript = None
        if job.transcript_path and Path(job.transcript_path).exists():
            text = Path(job.transcript_path).read_text(encoding="utf-8").strip()
            if text:
                existing_transcript = text

        if existing_transcript:
            job.status = JobStatus.PROFILING
            storage.save_job(job)
            transcript = existing_transcript
            profile = await asyncio.to_thread(
                profile_candidate_against_jd,
                transcript,
                job.jd_text,
                job.candidate_name,
                job.title,
                job.resume_text,
                job.interviewer_notes,
            )
        else:
            transcript, profile = await asyncio.to_thread(
                transcribe_and_profile,
                audio_path,
                job.jd_text,
                job.candidate_name,
                job.title,
                job.resume_text,
                job.interviewer_notes,
            )

        reports_dir = Path(settings.reports_dir)
        reports_dir.mkdir(parents=True, exist_ok=True)

        transcript_path = reports_dir / f"{job.id}_transcript.txt"
        transcript_path.write_text(transcript, encoding="utf-8")

        report_html = render_profile_html(profile, job.jd_name)
        report_path = reports_dir / f"{job.id}_report.html"
        report_path.write_text(report_html, encoding="utf-8")

        job.transcript_path = str(transcript_path)
        job.report_path = str(report_path)
        job.profile = profile
        job.status = JobStatus.EMAILING
        storage.save_job(job)

        await send_candidate_report_email(
            profile=profile,
            jd_name=job.jd_name,
            transcript_text=transcript,
            recipients=job.recipients,
        )

        job.status = JobStatus.COMPLETED
        job.error_message = None
        storage.save_job(job)
        logger.info(
            "[%s] Pipeline completed: %s -> %d%% (%s)",
            job.id,
            profile.candidate_name,
            profile.overall_fit_score,
            profile.hiring_recommendation,
        )
        return job

    except Exception as exc:
        logger.exception("[%s] Pipeline failed: %s", job_id, exc)
        storage.update_status(job_id, JobStatus.FAILED, error_message=str(exc))
        raise


async def retry_job_profiling(job_id: str) -> InterviewJob:
    """Re-runs transcription/profiling/emailing using the saved local audio recording."""
    job = storage.get_job(job_id)
    if not job:
        raise ValueError(f"Job not found: {job_id}")
    if not job.audio_path or not Path(job.audio_path).exists():
        raise FileNotFoundError(
            "No saved audio recording found for this job. Please re-upload audio or join again."
        )
    return await process_audio_and_email(job.id, job.audio_path)


async def resend_job_email(
    job_id: str, override_recipients: Optional[List[str]] = None
) -> bool:
    """Resends the already-generated candidate report email without re-running AI."""
    job = storage.get_job(job_id)
    if not job or not job.profile:
        raise ValueError("Candidate profile is not ready yet for this job.")

    transcript_text = ""
    if job.transcript_path and Path(job.transcript_path).exists():
        transcript_text = Path(job.transcript_path).read_text(encoding="utf-8")

    recipients = override_recipients or job.recipients or settings.default_email_recipients
    sent = await send_candidate_report_email(
        profile=job.profile,
        jd_name=job.jd_name,
        transcript_text=transcript_text,
        recipients=recipients,
    )
    if sent:
        job.status = JobStatus.COMPLETED
        job.error_message = None
        storage.save_job(job)
    return sent


async def run_meet_bot_job(job_id: str) -> None:
    """
    Full automated pipeline:
    1. Join Google Meet & record audio
    2. Transcribe Urdu audio & profile against JD (+ optional CV)
    3. Email the scorecard
    """
    job = storage.get_job(job_id)
    if not job or not job.meet_url:
        logger.error("Cannot run Meet bot: invalid job or missing meet_url (%s)", job_id)
        return

    bot = MeetRecorderBot(job_id=job.id, meet_url=job.meet_url)
    try:
        storage.update_status(job_id, JobStatus.JOINING)
        storage.update_status(job_id, JobStatus.RECORDING)
        audio_path = await bot.join_and_record()
        await process_audio_and_email(job_id=job.id, audio_path=audio_path)
    except Exception as exc:
        logger.exception("[%s] Meet bot job failed: %s", job_id, exc)
        latest = storage.get_job(job_id)
        if latest:
            if bot.diagnostic_screenshot_path:
                latest.diagnostic_screenshot_path = bot.diagnostic_screenshot_path
            latest.status = JobStatus.FAILED
            latest.error_message = str(exc)
            storage.save_job(latest)
