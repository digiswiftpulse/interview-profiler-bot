import logging
from email.message import EmailMessage
from pathlib import Path
from typing import List, Optional

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import get_templates_dir, settings
from app.models import CandidateProfile

logger = logging.getLogger(__name__)

TEMPLATES_DIR = get_templates_dir()
jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def _score_colors(score: int) -> tuple[str, str]:
    if score >= 75:
        return "#166534", "#dcfce7"  # green
    if score >= 55:
        return "#92400e", "#fef3c7"  # amber
    return "#991b1b", "#fee2e2"      # red


def render_profile_html(profile: CandidateProfile, jd_name: str) -> str:
    template = jinja_env.get_template("report_email.html")
    score_color, score_bg = _score_colors(profile.overall_fit_score)
    return template.render(
        profile=profile,
        jd_name=jd_name,
        score_color=score_color,
        score_bg=score_bg,
    )


async def send_candidate_report_email(
    profile: CandidateProfile,
    jd_name: str,
    transcript_text: str,
    recipients: Optional[List[str]] = None,
) -> bool:
    to_list = recipients or settings.default_email_recipients
    if not to_list:
        logger.warning("No email recipients configured. Skipping email delivery.")
        return False

    if not settings.smtp_username or not settings.smtp_password:
        logger.warning("SMTP credentials not configured in .env. Skipping email delivery.")
        return False

    html_body = render_profile_html(profile, jd_name)

    msg = EmailMessage()
    msg["Subject"] = (
        f"[Interview Profile] {profile.candidate_name} — "
        f"{profile.overall_fit_score}% Fit ({profile.hiring_recommendation}) | {profile.role_title}"
    )
    msg["From"] = settings.email_from or settings.smtp_username
    msg["To"] = ", ".join(to_list)

    plain_summary = (
        f"Candidate: {profile.candidate_name}\n"
        f"Role: {profile.role_title}\n"
        f"Overall JD Fit: {profile.overall_fit_score}%\n"
        f"Recommendation: {profile.hiring_recommendation}\n\n"
        f"Summary:\n{profile.executive_summary}\n\n"
        f"Open the HTML version of this email for the full scorecard, or view the attached transcript and JSON report."
    )
    msg.set_content(plain_summary)
    msg.add_alternative(html_body, subtype="html")

    safe_candidate = "".join(
        c if c.isalnum() or c in ("-", "_") else "_" for c in profile.candidate_name
    ).strip("_") or "candidate"

    msg.add_attachment(
        transcript_text.encode("utf-8"),
        maintype="text",
        subtype="plain",
        filename=f"{safe_candidate}_transcript.txt",
    )
    msg.add_attachment(
        profile.model_dump_json(indent=2).encode("utf-8"),
        maintype="application",
        subtype="json",
        filename=f"{safe_candidate}_profile.json",
    )

    logger.info("Sending candidate report email to %s via %s:%s", to_list, settings.smtp_host, settings.smtp_port)
    await aiosmtplib.send(
        msg,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_username,
        password=settings.smtp_password,
        start_tls=settings.smtp_use_tls,
    )
    logger.info("Email sent successfully for %s.", profile.candidate_name)
    return True
