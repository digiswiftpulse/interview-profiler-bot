import logging
import time
from pathlib import Path
from typing import Optional, Tuple

from google import genai
from google.genai import types

from app.config import settings
from app.models import CandidateProfile

logger = logging.getLogger(__name__)


def _get_client() -> genai.Client:
    if not settings.gemini_api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it in Settings & Connections to enable Urdu transcription and profiling."
        )
    return genai.Client(api_key=settings.gemini_api_key)


def _transcript_style_instruction() -> str:
    style = settings.transcript_style.lower()
    if style == "urdu_script":
        return (
            "Write Urdu speech in native Urdu script (اردو), keeping English technical/business terms in English."
        )
    if style == "english_translated":
        return (
            "Translate all Urdu speech accurately into clear, natural English while preserving technical nuance."
        )
    return (
        "Write Urdu speech in clean, readable Roman Urdu (e.g., 'Maine 4 saal Python aur FastAPI pe kaam kiya hai'), "
        "keeping English technical/business terms intact."
    )


def transcribe_urdu_interview(audio_path: str, candidate_name: str) -> str:
    """
    Uploads the interview audio to Gemini and produces a speaker-diarized transcript
    optimized for Urdu + English code-switched interviews.
    """
    client = _get_client()
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    logger.info("Uploading audio (%s) to Gemini for Urdu transcription...", path.name)
    uploaded_file = client.files.upload(file=str(path))

    try:
        while getattr(uploaded_file, "state", None) and str(uploaded_file.state).endswith("PROCESSING"):
            time.sleep(2)
            uploaded_file = client.files.get(name=uploaded_file.name)

        prompt = f"""You are an expert bilingual Urdu-English interview transcriber.
This audio is a job interview conducted primarily in Urdu with natural English technical/business code-switching.
The candidate's name is: {candidate_name}.

Instructions:
1. Produce a complete, accurate, speaker-labeled transcript.
2. Label speakers clearly as **Interviewer** (or Interviewer 1 / Interviewer 2 if multiple) and **Candidate ({candidate_name})**.
3. Include timestamps in `[MM:SS]` format at each speaker turn.
4. {_transcript_style_instruction()}
5. Do NOT summarize or skip parts of the conversation. Transcribe faithfully.
6. If any segment is inaudible, mark it as `[inaudible]`.
"""

        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[uploaded_file, prompt],
            config=types.GenerateContentConfig(temperature=0.1),
        )
        transcript = (response.text or "").strip()
        if not transcript:
            raise RuntimeError("Gemini returned an empty transcript.")
        return transcript
    finally:
        try:
            client.files.delete(name=uploaded_file.name)
        except Exception as exc:
            logger.warning("Could not delete remote Gemini audio file: %s", exc)


def profile_candidate_against_jd(
    transcript: str,
    jd_text: str,
    candidate_name: str,
    role_title: str,
    resume_text: Optional[str] = None,
    interviewer_notes: Optional[str] = None,
) -> CandidateProfile:
    """
    Evaluates the candidate's interview transcript (plus optional CV/resume & interviewer notes)
    against the Job Description and any custom evaluation rubric weights.
    """
    client = _get_client()

    cv_block = ""
    if resume_text and resume_text.strip():
        cv_block = f"""
--- CANDIDATE CV / RESUME ---
{resume_text.strip()}

IMPORTANT CV CROSS-CHECK INSTRUCTIONS:
- Compare the candidate's CV claims against what they actually demonstrated in the interview.
- Populate `cv_verified_claims` with concrete CV skills/projects the candidate backed up with real depth.
- Populate `cv_discrepancies` with any mismatch, exaggeration, or gap between the CV and their interview answers.
"""

    notes_block = ""
    if interviewer_notes and interviewer_notes.strip():
        notes_block = f"""
--- INTERVIEWER NOTES ---
{interviewer_notes.strip()}
"""

    prompt = f"""You are a senior technical recruiter and hiring committee evaluator.
Your task is to objectively evaluate a candidate's job interview (conducted in Urdu/English) against the provided Job Description (JD).

Write all report fields in **{settings.report_language}**. When quoting the candidate as evidence, you may include their original Roman Urdu/Urdu phrase with a concise English translation in parentheses if helpful.

Candidate Name: {candidate_name}
Role Title: {role_title}

--- JOB DESCRIPTION (JD) & RUBRIC ---
{jd_text}
{cv_block}
{notes_block}
--- INTERVIEW TRANSCRIPT ---
{transcript}

--- EVALUATION GUIDELINES ---
1. **Be strictly evidence-based**: Only credit skills or experience the candidate actually demonstrated or explained with concrete detail. Do NOT hallucinate or assume unstated skills.
2. **Respect Custom Rubric Weights**: If the JD specifies an `Evaluation Weights` or rubric section (e.g., Technical 40%, Problem Solving 30%, Communication 20%, Culture 10%), calculate `overall_fit_score` strictly following those weights.
3. **Overall Fit Score (0-100)**:
   - 85-100: Strong Hire (exceeds or clearly meets almost all must-have JD requirements with real depth)
   - 70-84: Hire (meets core must-haves, minor trainable gaps)
   - 50-69: Hold / Needs Follow-up (mixed signals or key areas not sufficiently verified)
   - 0-49: No Hire (missing critical must-have requirements or major red flags)
4. **Strengths**: List 3-6 specific strengths with direct evidence quotes from the interview.
5. **Weaknesses & Gaps**: List concrete gaps relative to the JD with severity (Low, Medium, High).
6. **JD Requirements Matrix**: Break down the key requirements from the JD and rate each as `Met`, `Partial`, `Not Met`, or `Not Assessed`, with a 0-100 score and specific notes.
7. **Communication Assessment**: Evaluate clarity, confidence, and structured thinking (accounting naturally for Urdu/English code-switching without penalizing speaking Urdu).
8. **Red Flags**: Mention any inconsistencies, vague/rehearsed answers lacking depth, attitude concerns, or leave empty if none.
9. **Suggested Follow-up Questions**: Provide 3-5 targeted questions for the next interview round to probe unassessed or weak areas.
"""

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=CandidateProfile,
        ),
    )

    if response.parsed is not None and isinstance(response.parsed, CandidateProfile):
        return response.parsed

    raw_json = (response.text or "").strip()
    if not raw_json:
        raise RuntimeError("Gemini returned an empty candidate profile.")
    return CandidateProfile.model_validate_json(raw_json)


def transcribe_and_profile(
    audio_path: str,
    jd_text: str,
    candidate_name: str,
    role_title: str,
    resume_text: Optional[str] = None,
    interviewer_notes: Optional[str] = None,
) -> Tuple[str, CandidateProfile]:
    transcript = transcribe_urdu_interview(audio_path, candidate_name)
    profile = profile_candidate_against_jd(
        transcript=transcript,
        jd_text=jd_text,
        candidate_name=candidate_name,
        role_title=role_title,
        resume_text=resume_text,
        interviewer_notes=interviewer_notes,
    )
    return transcript, profile
