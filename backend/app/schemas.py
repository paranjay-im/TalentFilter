from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


# ------------------------------
# Stage Schemas (skill contracts)
# ------------------------------

class Stage0Response(BaseModel):
    raw_text: str
    char_count: int
    extraction_method: str
    warnings: List[str]


class Stage1Request(BaseModel):
    job_description_text: str


class Stage1Response(BaseModel):
    role_title: Optional[str] = None
    seniority: Optional[str] = None
    domain: Optional[str] = None
    must_have_skills: List[str] = Field(default_factory=list)
    nice_to_have_skills: List[str] = Field(default_factory=list)
    years_experience_min: Optional[float] = None
    years_experience_max: Optional[float] = None
    key_responsibilities: List[str] = Field(default_factory=list)
    important_keywords: List[str] = Field(default_factory=list)
    location_requirement: Optional[str] = None
    team_context: Optional[str] = None


class Stage2Request(BaseModel):
    resume_text: str


class CompanyEntry(BaseModel):
    name: str
    role: str
    start_year: Optional[int] = None
    end_year: Optional[int] = None
    is_current: bool
    duration_months: Optional[int] = None


class EducationEntry(BaseModel):
    degree: str
    field: str
    institution: str
    year: Optional[int] = None


class Stage2Response(BaseModel):
    candidate_name: str
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    total_years_experience: Optional[float] = None
    skills: List[str] = Field(default_factory=list)
    companies: List[CompanyEntry] = Field(default_factory=list)
    education: List[EducationEntry] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    achievements: List[str] = Field(default_factory=list)
    employment_gaps: List[str] = Field(default_factory=list)
    raw_text: str


class Stage3Request(BaseModel):
    jd_object: Dict[str, Any]
    resume_object: Dict[str, Any]
    rubric_weights: Dict[str, int]


class CategoryScores(BaseModel):
    core_skills: int
    experience: int
    impact: int
    domain_fit: int
    education: int
    ats_communication: int


class EvidenceEntry(BaseModel):
    claim: str
    resume_line: str


class Stage3Response(BaseModel):
    candidate_name: str
    overall_score: int = Field(..., ge=0, le=100)
    recommendation: str
    category_scores: CategoryScores
    raw_score_before_penalties: int
    penalties_applied: int
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    nice_to_have_matched: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)
    risk_flags: List[str] = Field(default_factory=list)
    evidence: List[EvidenceEntry] = Field(default_factory=list)
    one_line_summary: str


# ------------------------------
# API Schemas
# ------------------------------

class JobCreateResponse(BaseModel):
    job_id: str
    status: str
    created_at: datetime


class JobListItem(BaseModel):
    job_id: str
    status: str
    jd_filename: Optional[str]
    created_at: datetime
    updated_at: datetime
    candidate_count: int
    scored_count: int
    failed_count: int


class CandidateResult(BaseModel):
    candidate_id: str
    filename: str
    status: str
    overall_score: Optional[int]
    recommendation: Optional[str]
    one_line_summary: Optional[str]
    stage3_response: Optional[Stage3Response]
    error_message: Optional[str]


class StagePayload(BaseModel):
    label: str
    body: Any


class PipelineStageEvent(BaseModel):
    scope: str
    stage: str
    status: str
    candidate_id: Optional[str] = None
    filename: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    request: Optional[StagePayload] = None
    response: Optional[StagePayload] = None
    error_message: Optional[str] = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    jd_filename: Optional[str]
    rubric_preset: Optional[str]
    jd_object: Optional[Stage1Response]
    created_at: datetime
    updated_at: datetime
    error_message: Optional[str]
    candidates: List[CandidateResult]
    pipeline_events: List[PipelineStageEvent] = Field(default_factory=list)


class SSEResponse(BaseModel):
    event: str
    data: Dict[str, Any]
