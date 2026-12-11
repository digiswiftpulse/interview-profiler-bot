"""
MCP (Model Context Protocol) Server for AI Interview Profiler.

Allows Claude Desktop, Claude Code, and any MCP-compatible client to:
- List scheduled & completed interviews
- Read full candidate profiles (JD fit scores, strengths, gaps, CV cross-checks)
- Read and search Urdu/English interview transcripts
- Compare & rank candidates for a Job Description
- Read, create, or update Job Descriptions & rubrics
"""

import json
from pathlib import Path
from typing import Optional

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore

from app.config import settings
from app.storage import storage

mcp = MCPServer("interview-profiler")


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
    """
    Retrieve the full speaker-diarized Urdu/English transcript for a given interview job_id.
    """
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
def list_job_descriptions() -> str:
    """List all saved Job Descriptions (JDs) and their evaluation rubrics."""
    jds = storage.list_jds()
    return json.dumps(
        {
            "count": len(jds),
            "jds": [{"name": k, "content": v} for k, v in jds.items()],
        },
        indent=2,
    )


@mcp.tool()
def save_job_description(name: str, content: str) -> str:
    """Create or update a Job Description (JD) by short name (e.g., 'backend_engineer')."""
    saved_name = storage.save_jd(name, content)
    return json.dumps({"status": "saved", "jd_name": saved_name})


def run_mcp_server() -> None:
    """Starts the MCP server over stdio for Claude Desktop / Claude Code."""
    settings.ensure_directories()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    run_mcp_server()
