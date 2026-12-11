import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.config import settings
from app.models import InterviewJob, JobStatus
from app.storage import storage

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
MEET_URL_REGEX = re.compile(r"https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}", re.IGNORECASE)
JD_TAG_REGEX = re.compile(r"\[JD:\s*([^\]]+)\]", re.IGNORECASE)
CANDIDATE_TAG_REGEX = re.compile(r"\[Candidate:\s*([^\]]+)\]", re.IGNORECASE)
NOTIFY_TAG_REGEX = re.compile(r"\[Notify:\s*([^\]]+)\]", re.IGNORECASE)


def extract_meet_url(event: Dict) -> Optional[str]:
    if event.get("hangoutLink"):
        return event["hangoutLink"]

    conf = event.get("conferenceData", {})
    for ep in conf.get("entryPoints", []):
        if ep.get("entryPointType") == "video" and ep.get("uri"):
            if "meet.google.com" in ep["uri"]:
                return ep["uri"]

    for field in (event.get("location", ""), event.get("description", "")):
        if field:
            match = MEET_URL_REGEX.search(field)
            if match:
                return match.group(0)

    return None


def matches_trigger_keywords(summary: str, description: str) -> bool:
    keywords = settings.trigger_keyword_list
    if not keywords:
        return True
    haystack = f"{summary}\n{description}".lower()
    return any(kw in haystack for kw in keywords)


def resolve_jd_for_event(summary: str, description: str) -> Tuple[str, str]:
    jds = storage.list_jds()
    combined = f"{summary}\n{description}"

    # 1. Explicit [JD: name] tag
    tag_match = JD_TAG_REGEX.search(combined)
    if tag_match:
        requested = tag_match.group(1).strip()
        content = storage.get_jd(requested)
        if content:
            return requested, content

    # 2. Match saved JD filename against event title/description
    lowered_combined = combined.lower()
    for jd_name, jd_content in jds.items():
        tokens = [t for t in re.split(r"[-_\s]+", jd_name.lower()) if len(t) > 2]
        if tokens and all(tok in lowered_combined for tok in tokens):
            return jd_name, jd_content

    # 3. Inline JD block in description (lines after "JD:")
    inline_match = re.search(r"(?:^|\n)JD:\s*(.+)", description, re.IGNORECASE | re.DOTALL)
    if inline_match and len(inline_match.group(1).strip()) > 30:
        return "inline_calendar_jd", inline_match.group(1).strip()

    # 4. Fallback to first available JD in jds/
    if jds:
        first_name = next(iter(jds))
        return first_name, jds[first_name]

    return (
        "general_interview",
        "Evaluate the candidate's overall technical competence, problem-solving, communication, and role readiness.",
    )


def extract_candidate_name(event: Dict) -> str:
    summary = event.get("summary", "Interview")
    description = event.get("description", "")

    tag_match = CANDIDATE_TAG_REGEX.search(f"{summary}\n{description}")
    if tag_match:
        return tag_match.group(1).strip()

    # Common title patterns: "Interview - Ali Khan", "Technical Interview: Sara Ahmed"
    for sep in (" - ", " | ", ": ", " with "):
        if sep in summary.lower():
            idx = summary.lower().find(sep)
            candidate_part = summary[idx + len(sep) :].strip()
            candidate_part = JD_TAG_REGEX.sub("", candidate_part).strip()
            if candidate_part:
                return candidate_part

    # Fallback: first non-self attendee displayName or email prefix
    for attendee in event.get("attendees", []):
        if not attendee.get("self") and not attendee.get("organizer"):
            if attendee.get("displayName"):
                return attendee["displayName"]
            if attendee.get("email"):
                return attendee["email"].split("@")[0].replace(".", " ").title()

    return summary


def extract_recipients(description: str) -> List[str]:
    recipients = list(settings.default_email_recipients)
    match = NOTIFY_TAG_REGEX.search(description or "")
    if match:
        extra = [e.strip() for e in match.group(1).split(",") if e.strip()]
        for addr in extra:
            if addr not in recipients:
                recipients.append(addr)
    return recipients


def _load_calendar_credentials() -> Optional[Credentials]:
    token_path = Path(settings.google_token_file)
    if not token_path.exists():
        logger.warning(
            "Google Calendar token not found at %s. Run scripts/auth_calendar.py first.",
            token_path,
        )
        return None

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def fetch_upcoming_interview_jobs() -> List[InterviewJob]:
    """
    Polls Google Calendar for upcoming Google Meet interviews and registers new jobs in storage.
    Returns newly created or due jobs ready to be scheduled.
    """
    if not settings.calendar_sync_enabled:
        return []

    creds = _load_calendar_credentials()
    if not creds:
        return []

    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    now = datetime.now(timezone.utc)
    time_min = (now - timedelta(minutes=5)).isoformat()
    time_max = (now + timedelta(hours=24)).isoformat()

    events_result = (
        service.events()
        .list(
            calendarId=settings.google_calendar_id,
            timeMin=time_min,
            timeMax=time_max,
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )
    events = events_result.get("items", [])
    created_jobs: List[InterviewJob] = []

    for event in events:
        event_id = event.get("id")
        if not event_id:
            continue

        if storage.get_by_calendar_event_id(event_id):
            continue

        meet_url = extract_meet_url(event)
        if not meet_url:
            continue

        summary = event.get("summary", "Untitled Interview")
        description = event.get("description", "")

        if not matches_trigger_keywords(summary, description):
            continue

        start_raw = event.get("start", {}).get("dateTime")
        if not start_raw:
            continue
        scheduled_start = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))

        jd_name, jd_text = resolve_jd_for_event(summary, description)
        candidate_name = extract_candidate_name(event)
        recipients = extract_recipients(description)

        job = InterviewJob(
            id=f"job_{uuid.uuid4().hex[:10]}",
            calendar_event_id=event_id,
            title=summary,
            candidate_name=candidate_name,
            meet_url=meet_url,
            jd_name=jd_name,
            jd_text=jd_text,
            recipients=recipients,
            scheduled_start=scheduled_start,
            status=JobStatus.SCHEDULED,
        )
        storage.save_job(job)
        created_jobs.append(job)
        logger.info(
            "Scheduled Meet bot for '%s' (Candidate: %s, JD: %s) at %s",
            summary,
            candidate_name,
            jd_name,
            scheduled_start.isoformat(),
        )

    return created_jobs
