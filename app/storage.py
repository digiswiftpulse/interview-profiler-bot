import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from app.config import settings
from app.models import InterviewJob, JobStatus


class Storage:
    def __init__(self, db_path: Optional[str] = None) -> None:
        settings.ensure_directories()
        self.db_path = db_path or str(Path(settings.data_dir) / "interviews.db")
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS interview_jobs (
                    id TEXT PRIMARY KEY,
                    calendar_event_id TEXT UNIQUE,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_job(self, job: InterviewJob) -> InterviewJob:
        job.updated_at = datetime.utcnow()
        payload = job.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO interview_jobs (id, calendar_event_id, status, payload, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = excluded.status,
                    payload = excluded.payload,
                    updated_at = excluded.updated_at
                """,
                (
                    job.id,
                    job.calendar_event_id,
                    job.status.value,
                    payload,
                    job.created_at.isoformat(),
                    job.updated_at.isoformat(),
                ),
            )
            conn.commit()
        return job

    def get_job(self, job_id: str) -> Optional[InterviewJob]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM interview_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        if not row:
            return None
        return InterviewJob.model_validate_json(row["payload"])

    def get_by_calendar_event_id(self, event_id: str) -> Optional[InterviewJob]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM interview_jobs WHERE calendar_event_id = ?",
                (event_id,),
            ).fetchone()
        if not row:
            return None
        return InterviewJob.model_validate_json(row["payload"])

    def list_jobs(self, limit: int = 50) -> List[InterviewJob]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM interview_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [InterviewJob.model_validate_json(r["payload"]) for r in rows]

    def update_status(
        self, job_id: str, status: JobStatus, error_message: Optional[str] = None
    ) -> Optional[InterviewJob]:
        job = self.get_job(job_id)
        if not job:
            return None
        job.status = status
        if error_message is not None:
            job.error_message = error_message
        return self.save_job(job)

    # --- Job Description (JD) File Management ---
    def list_jds(self) -> Dict[str, str]:
        jds_path = Path(settings.jds_dir)
        jds_path.mkdir(parents=True, exist_ok=True)
        result: Dict[str, str] = {}
        for file_path in sorted(jds_path.glob("*.md")) + sorted(jds_path.glob("*.txt")):
            result[file_path.stem] = file_path.read_text(encoding="utf-8")
        return result

    def save_jd(self, name: str, content: str) -> str:
        safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in name.strip())
        safe_name = safe_name.strip("_").lower() or "untitled_jd"
        jds_path = Path(settings.jds_dir)
        jds_path.mkdir(parents=True, exist_ok=True)
        target = jds_path / f"{safe_name}.md"
        target.write_text(content.strip() + "\n", encoding="utf-8")
        return safe_name

    def get_jd(self, name: str) -> Optional[str]:
        jds = self.list_jds()
        if name in jds:
            return jds[name]
        lowered = name.lower()
        for key, value in jds.items():
            if key.lower() == lowered:
                return value
        return None


storage = Storage()
