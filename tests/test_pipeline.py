from app.calendar_sync import (
    extract_candidate_name,
    extract_meet_url,
    extract_recipients,
    matches_trigger_keywords,
    resolve_jd_for_event,
)
from app.emailer import render_profile_html
from app.models import (
    CandidateProfile,
    CandidateStrength,
    CandidateWeakness,
    CommunicationAssessment,
    JDRequirementEvaluation,
)
from app.resume_parser import extract_resume_text


def test_extract_meet_url_from_hangout_link():
    event = {"hangoutLink": "https://meet.google.com/abc-defg-hij"}
    assert extract_meet_url(event) == "https://meet.google.com/abc-defg-hij"


def test_extract_meet_url_from_description():
    event = {"description": "Please join here: https://meet.google.com/xyz-mnop-qrs"}
    assert extract_meet_url(event) == "https://meet.google.com/xyz-mnop-qrs"


def test_extract_candidate_name_from_title_and_tag():
    assert extract_candidate_name({"summary": "Technical Interview - Ali Khan"}) == "Ali Khan"
    assert (
        extract_candidate_name(
            {"summary": "Screening", "description": "[Candidate: Sara Ahmed]"}
        )
        == "Sara Ahmed"
    )


def test_trigger_keywords_match():
    assert matches_trigger_keywords("Backend Interview - Bilal", "")
    assert not matches_trigger_keywords("Weekly Standup", "Team sync")


def test_extract_recipients_merges_notify_tag():
    recs = extract_recipients("Notes [Notify: cto@company.com, hr@company.com]")
    assert "cto@company.com" in recs
    assert "hr@company.com" in recs


def test_resolve_jd_inline():
    name, text = resolve_jd_for_event(
        "Interview - Test",
        "JD: We need a senior mobile developer with 5+ years of Flutter and Firebase production experience.",
    )
    assert name == "inline_calendar_jd"
    assert "Flutter" in text


def test_render_profile_html_contains_key_sections():
    profile = CandidateProfile(
        candidate_name="Hamza Tariq",
        role_title="Senior Backend Engineer",
        overall_fit_score=86,
        hiring_recommendation="Strong Hire",
        executive_summary="Strong backend engineer with deep PostgreSQL and FastAPI experience.",
        strengths=[
            CandidateStrength(
                title="Database Performance",
                detail="Optimized slow queries under high load.",
                evidence_quote="Humne indexing aur query plan tuning se latency 80% kam ki.",
            )
        ],
        weaknesses_and_gaps=[
            CandidateWeakness(
                title="Limited Kafka Experience",
                detail="Has used Redis queues but not Kafka in production.",
                severity="Low",
            )
        ],
        jd_requirements_matrix=[
            JDRequirementEvaluation(
                requirement="4+ years Python/FastAPI",
                status="Met",
                score=92,
                notes="5 years of production FastAPI experience.",
            )
        ],
        communication_assessment=CommunicationAssessment(
            clarity_score=90,
            confidence_score=88,
            language_notes="Clear and structured Urdu/English technical explanation.",
        ),
        cv_verified_claims=["Confirmed 5 years FastAPI production API experience."],
        cv_discrepancies=["CV listed Kafka, but candidate had only used Redis queues."],
        red_flags=[],
        suggested_followup_questions=["Describe a zero-downtime DB migration you led."],
    )
    html = render_profile_html(profile, "sample_backend_engineer")
    assert "Hamza Tariq" in html
    assert "86%" in html
    assert "Strong Hire" in html
    assert "Database Performance" in html
    assert "Limited Kafka Experience" in html
    assert "CV / Resume Cross-Check" in html
    assert "CV listed Kafka" in html
    assert "Print / Save as PDF" in html


def test_extract_resume_text_from_txt(tmp_path):
    cv = tmp_path / "candidate_cv.txt"
    cv.write_text("Ali Khan\n5 years Python, FastAPI, PostgreSQL\n", encoding="utf-8")
    text = extract_resume_text(str(cv))
    assert "Ali Khan" in text
    assert "FastAPI" in text


def test_mcp_server_tools_return_valid_json():
    import json
    from app.mcp_server import (
        compare_candidates,
        get_app_settings,
        list_interviews,
        list_job_descriptions,
    )

    jds = json.loads(list_job_descriptions())
    assert "jds" in jds
    interviews = json.loads(list_interviews())
    assert "interviews" in interviews
    board = json.loads(compare_candidates())
    assert "leaderboard" in board
    cfg = json.loads(get_app_settings())
    assert "gemini_model" in cfg
    assert "bot_background_mode" in cfg
