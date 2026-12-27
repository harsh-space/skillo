from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field
from app.version import PIPELINE_VERSION, TAXONOMY_VERSION


class CandidateRole(BaseModel):
    role_id: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=120)
    score: float = Field(..., ge=0.0, le=1.0)


class GoalParseRequest(BaseModel):
    goal_text: str = Field(..., min_length=1, max_length=1000)


class GoalParseResponse(BaseModel):
    target_role: Optional[str] = None
    target_role_id: Optional[str] = None
    target_skills: List[str] = Field(default_factory=list)
    parsed_intent: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    is_ambiguous: bool = False
    status: Literal["matched", "ambiguous", "out_of_scope"] = "matched"
    candidate_roles: List[CandidateRole] = Field(default_factory=list)
    model_used: Optional[str] = None


class ResourceInfo(BaseModel):
    resource_id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(..., min_length=1, max_length=250)
    url: Optional[str] = None
    type: str = "course"  # course | project | assessment
    is_remedial: bool = False
    resource_status: Literal["verified", "unavailable"] = "verified"
    difficulty: Optional[Literal["beginner", "intermediate", "advanced"]] = None
    estimated_hours: Optional[float] = Field(default=None, ge=0.0, le=500.0)


class RoadmapStep(BaseModel):
    step_id: str = Field(..., min_length=1, max_length=150)
    step: int = Field(..., ge=1)
    skill_id: str = Field(..., min_length=1, max_length=120)
    skill_name: str = Field(..., min_length=1, max_length=200)
    resource: ResourceInfo
    type: str = "course"
    status: Literal["not_started", "in_progress", "completed", "skippable"] = "not_started"
    explanation: str = ""
    is_remedial: bool = False
    prerequisites: List[str] = Field(default_factory=list)
    gap_score: float = Field(default=0.0, ge=0.0, le=1.0)
    difficulty_stage: Literal["foundations", "core", "advanced", "remedial"] = "core"
    estimated_hours: float = Field(default=4.0, ge=0.0, le=500.0)


class GapSkillDetail(BaseModel):
    skill_id: str
    name: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    status: Literal["missing", "partial", "matched"]
    closest_matched_skill: Optional[str] = None
    match_tier: Optional[str] = None  # exact_or_alias | related_skill | dense_semantic | partial_match | tfidf | gap
    is_partial_match: bool = False


class GapSummary(BaseModel):
    missing_skills: List[str]
    matched_skills: List[str]
    partial_skills: List[str] = Field(default_factory=list)
    details: List[GapSkillDetail] = Field(default_factory=list)


class RecommendRequest(BaseModel):
    target_role_id: Optional[str] = Field(default=None, max_length=100)
    goal_text: Optional[str] = Field(default=None, max_length=1000)
    current_skills: List[str] = Field(default_factory=list, max_length=100)
    preferred_type: Optional[Literal["course", "project", "assessment"]] = "course"


class RoadmapResponse(BaseModel):
    target_role: str
    target_role_id: str
    roadmap: List[RoadmapStep]
    gap_summary: GapSummary
    total_estimated_hours: float = Field(default=0.0, ge=0.0)
    model_backend: str = "unavailable"
    taxonomy_version: str = TAXONOMY_VERSION
    pipeline_version: str = PIPELINE_VERSION
    updated_at: str


class FeedbackRequest(BaseModel):
    steps: List[RoadmapStep] = Field(..., max_length=100)
    step_id: str = Field(..., min_length=1, max_length=150)
    event: Literal["quiz_score", "completed", "skipped"]
    value: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class FeedbackResponse(BaseModel):
    message: str
    adaptation_applied: str
    updated_roadmap: List[RoadmapStep]
    newly_mastered_skill: Optional[str] = None
    gap_summary: Optional[GapSummary] = None


class ExplainRequest(BaseModel):
    step: RoadmapStep
    target_role: str = Field(..., min_length=1, max_length=120)
    all_steps: List[RoadmapStep] = Field(default_factory=list, max_length=100)


class ExplanationResponse(BaseModel):
    step_id: str
    skill_name: str
    explanation: str
    grounded_facts: Dict[str, Any]
    source: Literal["gemini", "template"] = "template"
