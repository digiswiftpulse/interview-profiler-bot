from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    SCHEDULED = "scheduled"
    JOINING = "joining"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    PROFILING = "profiling"
    EMAILING = "emailing"
    COMPLETED = "completed"
    FAILED = "failed"


class CandidateStrength(BaseModel):
    title: str = Field(description="Short title of the strength")
    detail: str = Field(description="Concrete explanation of why this is a strength")
    evidence_quote: str = Field(
        description="Direct quote or paraphrase from the interview demonstrating this strength"
    )


class CandidateWeakness(BaseModel):
    title: str = Field(description="Short title of the weakness or gap")
    detail: str = Field(description="Explanation of the gap against the JD")
    severity: str = Field(description="Low, Medium, or High")


class JDRequirementEvaluation(BaseModel):
    requirement: str = Field(description="Specific requirement from the Job Description")
    status: str = Field(description="Met, Partial, Not Met, or Not Assessed")
    score: int = Field(ge=0, le=100, description="Score from 0 to 100 for this requirement")
    notes: str = Field(description="Evidence-based justification from the interview")


class CommunicationAssessment(BaseModel):
    clarity_score: int = Field(ge=0, le=100)
    confidence_score: int = Field(ge=0, le=100)
    language_notes: str = Field(
        description="Observations on Urdu/English articulation, structure, and listening"
    )


class CandidateProfile(BaseModel):
    candidate_name: str
    role_title: str
    overall_fit_score: int = Field(
        ge=0, le=100, description="Overall weighted JD fit percentage from 0 to 100"
    )
    hiring_recommendation: str = Field(
        description="One of: Strong Hire, Hire, Hold / Needs Follow-up, No Hire"
    )
    executive_summary: str = Field(
        description="3-5 sentence concise summary of the candidate's fit for the role"
    )
    strengths: List[CandidateStrength] = Field(default_factory=list)
    weaknesses_and_gaps: List[CandidateWeakness] = Field(default_factory=list)
    jd_requirements_matrix: List[JDRequirementEvaluation] = Field(default_factory=list)
    communication_assessment: CommunicationAssessment
    cv_verified_claims: List[str] = Field(
        default_factory=list,
        description="Key claims from the candidate's CV/resume that were confirmed during the interview (empty if no CV provided)",
    )
    cv_discrepancies: List[str] = Field(
        default_factory=list,
        description="Inconsistencies or unverified exaggerations between the CV/resume and interview answers (empty if none or no CV provided)",
    )
    red_flags: List[str] = Field(default_factory=list)
    suggested_followup_questions: List[str] = Field(default_factory=list)


class InterviewJob(BaseModel):
    id: str
    calendar_event_id: Optional[str] = None
    title: str
    candidate_name: str
    meet_url: Optional[str] = None
    jd_name: str
    jd_text: str
    resume_path: Optional[str] = None
    resume_text: Optional[str] = None
    interviewer_notes: Optional[str] = None
    recipients: List[str] = Field(default_factory=list)
    scheduled_start: Optional[datetime] = None
    status: JobStatus = JobStatus.SCHEDULED
    audio_path: Optional[str] = None
    transcript_path: Optional[str] = None
    report_path: Optional[str] = None
    diagnostic_screenshot_path: Optional[str] = None
    profile: Optional[CandidateProfile] = None
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
